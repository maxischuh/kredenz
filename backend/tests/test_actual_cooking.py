"""Synthetic physical accounting, retry and stable-event acceptance."""
from datetime import datetime,timezone
from uuid import uuid4,UUID
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from app.modules.inventory.models import Lot,Allocation
from app.modules.planner.actual_models import CookingBatch,CookingInput,MealConsumption
from test_accounts import client
from test_imports import imports_api
from test_shopping_api import prepare,map_lines,plan_for,add_stock,recalc,all_items
from test_inventory import ingredient,component


def setup(imports_api):
    _,engine,ids,app,a = imports_api
    root,_,purchases = prepare(imports_api,'200 g synthetic ingredient')
    food = ingredient(a,root,'Synthetic actual input')
    map_lines(a,root,purchases,food['id'],['200'])
    meals = [{'local_date':day,'slot':slot,'production_key':'shared','recipe_version_id':purchases['recipe_version_id'],
              'diners':[{'guest_key':'solo','portions':portions}]} for day,slot,portions in
             [('2027-01-04','dinner','2'),('2027-01-05','lunch','1')]]
    path,plan = plan_for(a,root,purchases,meals)
    stock = add_stock(a,root,food['id'],'1000')
    app.state.clock = lambda: datetime(2027,1,6,12,tzinfo=timezone.utc)
    a = client(app,'a')
    plan['_production_revision'] = a.get(root+'/productions').json()[0]['revision']
    return root,path,plan,stock,a


def batch(plan,stock,quantity='3',used='600'):
    return {'client_operation_id':str(uuid4()),'production_id':plan['meals'][0]['production_id'],'expected_revision':plan['_production_revision'],
        'prepared_at':'2027-01-03T10:00:00Z','completed_at':'2027-01-03T11:00:00Z','actual_quantity':quantity,'unit':'count',
        'inputs':[{'lot_id':stock['id'],'expected_revision':stock['revision'],'quantity':used}],
        'storage':{'since':'2027-01-03T11:00:00Z','not_required_confirmed':True,'reviewed':True,'rule_source':'Synthetic reviewed no quantitative storage'},
        'output':{'prepared_at':'2027-01-03T10:00:00Z','available_at':'2027-01-03T11:00:00Z',
                  'deadline_policy':'not_required','storage_confirmed':True,'rule_source':'Synthetic reviewed actual food'}}


def completed(a,root,body):
    response = a.post(root+'/cooking/batches',json=body)
    assert response.status_code == 201,response.text
    return response.json()


def test_actual_yield_and_remaining_food_credit_once_across_meal_consumption_and_clone(imports_api):
    _,engine,_,_,_ = imports_api
    root,path,plan,stock,a = setup(imports_api)
    assert all_items(recalc(a,path))[0]['gross_qty'] == '600'
    body = batch(plan,stock)
    done = completed(a,root,body)
    assert completed(a,root,body) == done
    assert a.get(root+'/lots').json()[0]['quantity'] == '400'
    assert not all_items(recalc(a,path))
    food = a.get(root+'/cooking/finished-food').json()[0]
    event = plan['meals'][0]['event_id']
    consume = {'client_operation_id':str(uuid4()),'food_id':food['id'],'expected_revision':food['revision'],
        'expected_outcome_revision':0,'quantity':'2','at':'2027-01-04T18:00:00Z'}
    response = a.post(root+f'/meal-events/{event}/consumption',json=consume)
    assert response.status_code == 201,response.text
    assert response.json()['closed'] and response.json()['consumed_quantity'] == '2'
    assert a.post(root+f'/meal-events/{event}/consumption',json=consume).json() == response.json()
    assert a.get(root+'/cooking/finished-food').json()[0]['quantity'] == '1'
    assert not all_items(recalc(a,path))
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(CookingBatch)) == 1
        assert db.scalar(select(func.count()).select_from(CookingInput)) == 1
        assert db.scalar(select(func.count()).select_from(MealConsumption)) == 1
    # A confirmed-plan clone preserves consumption identity and cannot spend twice.
    draft = a.patch(path,json={'expected_revision':plan['revision'],'locks':{plan['meals'][0]['id']:True}})
    assert draft.status_code == 200,draft.text
    draft = draft.json()
    newpath = root+'/plans/'+draft['id']
    assert a.post(newpath+'/confirm',json={'expected_revision':draft['revision']}).status_code == 200
    assert a.get(root+f'/meal-events/{event}/outcome').json()['consumed_quantity'] == '2'
    assert not all_items(recalc(a,newpath))
    # No read or calendar passage consumes the remaining lunch.
    assert a.get(root+'/cooking/finished-food').json()[0]['quantity'] == '1'


def test_low_actual_yield_explicit_skipping_and_zero_yield_do_not_restore_spent_inputs(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    done = completed(a,root,batch(plan,stock,'2'))
    current = all_items(recalc(a,path))[0]
    assert current['gross_qty'] == '200' and current['stock_qty'] == '200'
    # Skip the unmet lunch explicitly; neither time nor actual yield invents consumption.
    event = plan['meals'][1]['event_id']
    skipped = {'client_operation_id':str(uuid4()),'expected_revision':0,'closed':True}
    response = a.put(root+f'/meal-events/{event}/outcome',json=skipped)
    assert response.status_code == 200 and response.json()['consumed_quantity'] == '0'
    assert not all_items(recalc(a,path))
    # A failed extra batch records zero output while spending physical ingredients.
    updated = a.get(root+'/lots').json()[0]
    body = batch(plan,updated,'0','100')
    body['expected_revision'] = a.get(root+'/productions').json()[0]['revision']
    zero = completed(a,root,body)
    assert zero['food_id'] is None
    assert a.get(root+'/lots').json()[0]['quantity'] == '300'
    assert len(a.get(root+'/cooking/finished-food').json()) == 1


def test_actual_actions_are_scoped_revision_checked_atomic_and_actor_wide_idempotent(imports_api):
    _,engine,ids,app,_ = imports_api
    root,path,plan,stock,a = setup(imports_api)
    c = client(app,'c')
    body = batch(plan,stock)
    assert c.post(root+'/cooking/batches',json=body).status_code == 404
    assert c.get(root+'/cooking/finished-food').status_code == 404
    other_root = f'/api/v1/households/{ids["y"]}'
    assert c.post(other_root+'/cooking/batches',json=body).status_code == 404
    assert c.get(other_root+'/meal-events/'+plan['meals'][0]['event_id']+'/outcome').status_code == 404
    stale = {**body,'inputs':[{**body['inputs'][0],'expected_revision':99}]}
    assert a.post(root+'/cooking/batches',json=stale).status_code == 409
    future = {**body,'completed_at':'2028-01-01T10:00:00Z','output':{**body['output'],'available_at':'2028-01-01T10:00:00Z'}}
    assert a.post(root+'/cooking/batches',json=future).status_code == 422
    duplicate = {**body,'inputs':body['inputs']*2}
    assert a.post(root+'/cooking/batches',json=duplicate).status_code == 422
    assert a.get(root+'/lots').json()[0]['quantity'] == '1000'
    done = completed(a,root,body)
    changed = {**body,'actual_quantity':'4'}
    assert a.post(root+'/cooking/batches',json=changed).json()['error']['code'] == 'OPERATION_ID_REUSED'
    event = plan['meals'][0]['event_id']
    collision = a.put(root+f'/meal-events/{event}/outcome',json={'client_operation_id':body['client_operation_id'],'expected_revision':0,'closed':True})
    assert collision.status_code == 409 and collision.json()['error']['code'] == 'OPERATION_ID_REUSED'
    assert c.get(root+f'/meal-events/{event}/outcome').status_code == 404
    assert a.get(root+'/lots').json()[0]['quantity'] == '400'


def test_original_deadline_cannot_be_extended_and_exclusive_consumption_boundary_rejects(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    edited = {key:value for key,value in stock.items() if key not in ('id','revision','label','reserved_qty','reservation_unit','reservations')}
    edited.update(expected_revision=stock['revision'],deadline_policy='exclusive',use_by='2027-01-05T12:00:00Z')
    response = a.put(root+'/lots/'+stock['id'],json=edited)
    assert response.status_code == 200,response.text
    stock = response.json()
    body = batch(plan,stock)
    refused = a.post(root+'/cooking/batches',json=body)
    assert refused.status_code == 409 and 'INPUT_DEADLINE_EXTENSION' in refused.json()['error']['params']['reasons']
    body['output'].update(deadline_policy='exclusive',use_by='2027-01-05T12:00:00Z')
    completed(a,root,body)
    food = a.get(root+'/cooking/finished-food').json()[0]
    consumption = {'client_operation_id':str(uuid4()),'food_id':food['id'],'expected_revision':food['revision'],
        'expected_outcome_revision':0,'quantity':'1','at':'2027-01-05T12:00:00Z'}
    event = plan['meals'][1]['event_id']
    refused = a.post(root+f'/meal-events/{event}/consumption',json=consumption)
    assert refused.status_code == 409 and 'CONSUMPTION' in refused.json()['error']['params']['reasons']
    assert a.get(root+'/cooking/finished-food').json()[0]['quantity'] == '3'


def test_component_actual_yield_replaces_raw_expansion_before_rebuying(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    definition = component(a,root,stock['ingredient_id'])
    recipes = a.get(root+'/recipes').json()['items']
    purchases = a.get(root+'/recipes/'+recipes[0]['id']+'/purchases').json()
    line = purchases['lines'][0]
    response = a.put(root+'/recipe-ingredients/'+line['id']+'/purchase',json={'expected_revision':line['revision'],
        'component_version_id':definition['id'],'quantity':'1000','unit':'g','confirmed':True})
    assert response.status_code == 200,response.text
    # Three portions need 3000 g sauce. 3600 g raw minus 1000 g physical stock.
    assert all_items(recalc(a,path))[0]['gross_qty'] == '3600'
    body = batch(plan,stock,'750','960')
    body.pop('production_id')
    body.update(component_version_id=definition['id'],expected_revision=definition['revision'],unit='g')
    result = completed(a,root,body)
    assert result['lot_id'] and not result['food_id']
    calculated = recalc(a,path)
    assert calculated['components'][0]['stock_qty'] == '750'
    assert calculated['components'][0]['residual_qty'] == '2250'
    assert all_items(calculated)[0]['gross_qty'] == '2700'
    assert completed(a,root,body) == result
    lots = a.get(root+'/lots').json()
    assert next(row for row in lots if row['ingredient_id'])['quantity'] == '40'


def test_other_fixed_production_stock_cannot_be_spent_by_actual_batch(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    recipes = a.get(root+'/recipes').json()['items']
    purchases = a.get(root+'/recipes/'+recipes[0]['id']+'/purchases').json()
    _,other = plan_for(a,root,purchases,week='2027-01-11')
    response = a.post(root+'/lots/'+stock['id']+'/reservations',json={'expected_revision':stock['revision'],
        'production_id':other['meals'][0]['production_id'],'quantity':'200'})
    assert response.status_code == 200,response.text
    stock = response.json()
    body = batch(plan,stock,used='900')
    refused = a.post(root+'/cooking/batches',json=body)
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'STOCK_OVERALLOCATED'
    assert a.get(root+'/lots').json()[0]['quantity'] == '1000'
    body['inputs'][0]['quantity'] = '600'
    completed(a,root,body)
    lot = a.get(root+'/lots').json()[0]
    assert lot['quantity'] == '400' and lot['reserved_qty'] == '200'
    assert len(lot['reservations']) == 1 and lot['reservations'][0]['production_id'] == other['meals'][0]['production_id']


def test_cooking_schedule_never_repeats_a_fully_finished_production(imports_api):
    from test_cooking_release import ready
    _,_,_,app,a = imports_api
    root,plan,_,_,stock = ready(imports_api)
    plan['_production_revision'] = next(row for row in a.get(root+'/productions').json() if row['id'] == plan['meals'][0]['production_id'])['revision']
    app.state.clock = lambda: datetime(2027,1,6,12,tzinfo=timezone.utc)
    a = client(app,'a')
    completed(a,root,batch(plan,stock,quantity='1.5',used='300'))
    schedule = a.get(root+'/plans/'+plan['id']+'/schedule')
    assert schedule.status_code == 200,schedule.text
    assert all(row['production_id'] != plan['meals'][0]['production_id'] for row in schedule.json()['steps'])


def test_purchase_transfer_audit_survives_actual_spending_without_returning_credit(imports_api):
    from decimal import Decimal as D
    from app.modules.shopping.models import ShoppingItem
    _,engine,_,_,_ = imports_api
    root,path,plan,stock,a = setup(imports_api)
    # Record a separate purchase, then transfer exactly its full amount to stock.
    item = all_items(recalc(a,path))[0]
    with Session(engine) as db,db.begin():
        row = db.get(ShoppingItem,UUID(item['id']))
        row.purchased_qty = D(600)
        row.revision += 1
    bought = add_stock(a,root,stock['ingredient_id'],'600',shopping_item_id=item['id'])
    result = completed(a,root,batch(plan,bought))
    assert result['food_id']
    with Session(engine) as db:
        row = db.get(Lot,UUID(bought['id']))
        assert row.quantity == 0 and row.transferred_quantity == 600
        assert db.get(ShoppingItem,UUID(item['id'])).purchased_qty == 0
    record = a.get(root+'/cooking/batches').json()[0]
    assert record['input_snapshot'][0]['quantity_used'] == '600'
    assert record['input_snapshot'][0]['lot_id'] == bought['id']
    assert not all_items(recalc(a,path))


def test_recorded_meal_cannot_be_reassigned_to_a_new_recipe_or_consumption_date(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    done = completed(a,root,batch(plan,stock))
    food = a.get(root+'/cooking/finished-food').json()[0]
    meal = plan['meals'][0]
    body = {'client_operation_id':str(uuid4()),'food_id':done['food_id'],'expected_revision':food['revision'],
        'expected_outcome_revision':0,'quantity':'2','at':'2027-01-04T18:00:00Z'}
    assert a.post(root+'/meal-events/'+meal['event_id']+'/consumption',json=body).status_code == 201
    change = {'id':meal['id'],'production_id':meal['production_id'],'recipe_version_id':meal['recipe_version_id'],
        'local_date':'2027-01-05','slot':meal['slot'],
        'diners':[{key:value for key,value in row.items() if key in ('membership_id','guest_key','portions')} for row in meal['diners']]}
    response = a.patch(path,json={'expected_revision':plan['revision'],'meals':[change]})
    assert response.status_code == 409 and response.json()['error']['code'] == 'ACTUAL_MEAL_IDENTITY_IMMUTABLE'
    assert a.get(path).json()['state'] == 'confirmed'


def test_populated_upgrade_preserves_original_transferred_purchase_quantity(imports_api):
    import os,subprocess,sys
    from pathlib import Path
    from decimal import Decimal as D
    from app.modules.shopping.models import ShoppingItem
    from conftest import migrate
    settings,engine,_,_,_ = imports_api
    root,path,_,stock,a = setup(imports_api)
    item = all_items(recalc(a,path))[0]
    with Session(engine) as db,db.begin():
        row = db.get(ShoppingItem,UUID(item['id']))
        row.purchased_qty = D(600)
        row.revision += 1
    bought = add_stock(a,root,stock['ingredient_id'],'600',shopping_item_id=item['id'])
    environment = {'PATH':os.defpath,'POSTGRES_HOST':settings.host,'POSTGRES_PORT':str(settings.port),
        'POSTGRES_USER':settings.user,'POSTGRES_DB':settings.db,'POSTGRES_PASSWORD':'synthetic'}
    subprocess.run([sys.executable,'-m','alembic','downgrade','0015'],cwd=Path(__file__).resolve().parents[1],
        env=environment,check=True,capture_output=True)
    migrate(settings)
    with Session(engine) as db:
        row = db.get(Lot,UUID(bought['id']))
        assert row.quantity == 600 and row.transferred_quantity == 600
        assert db.get(ShoppingItem,UUID(item['id'])).purchased_qty == 0


def test_cooking_input_suggestion_uses_reviewed_stock_and_never_spends_it(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    production = plan['meals'][0]['production_id']
    url = root+f'/productions/{production}/cooking-inputs'
    first = a.get(url)
    assert first.status_code == 200,first.text
    assert first.json() == {'production_id':production,'servings':'3','missing':[],
        'inputs':[{'lot_id':stock['id'],'quantity':'600','unit':'g'}]}
    assert a.get(root+'/lots').json()[0]['quantity'] == '1000'
    # The suggestion can be confirmed unchanged; a further batch starts from what is left.
    completed(a,root,batch(plan,stock,'2','700'))
    second = a.get(url).json()
    assert second['servings'] == '1' and second['inputs'][0]['quantity'] == '200' and second['missing'] == []
    completed(a,root,{**batch(plan,a.get(root+'/lots').json()[0],'1','200'),'expected_revision':a.get(root+'/productions').json()[0]['revision']})
    short = a.get(url).json()
    assert short['servings'] == '3' and short['inputs'][0]['quantity'] == '100'
    assert [(row['code'],row['quantity'],row['unit']) for row in short['missing']] == [('NOT_IN_STOCK','500','g')]


def test_cooking_input_suggestion_explains_unreviewed_stock_lines_and_other_holds(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    url = root+f'/productions/{plan["meals"][0]["production_id"]}/cooking-inputs'
    recipes = a.get(root+'/recipes').json()['items']
    purchases = a.get(root+'/recipes/'+recipes[0]['id']+'/purchases').json()
    _,other = plan_for(a,root,purchases,week='2027-01-11')
    held = a.post(root+'/lots/'+stock['id']+'/reservations',json={'expected_revision':stock['revision'],
        'production_id':other['meals'][0]['production_id'],'quantity':'200'})
    assert held.status_code == 200,held.text
    edited = {key:value for key,value in held.json().items() if key not in ('id','revision','label','reserved_qty','reservation_unit','reservations')}
    second = add_stock(a,root,stock['ingredient_id'],'500')
    assert a.get(url).json()['missing'] == []
    # Unreviewed stock is reported, not silently proposed as usable.
    changed = {key:value for key,value in second.items() if key not in ('id','revision','label','reserved_qty','reservation_unit','reservations')}
    response = a.put(root+'/lots/'+second['id'],json={**changed,'expected_revision':second['revision'],'quantity':'500','deadline_policy':'unknown','use_by':None})
    assert response.status_code == 200,response.text
    body = a.get(url).json()
    assert [row['quantity'] for row in body['inputs']] == ['600'] and body['inputs'][0]['lot_id'] == stock['id']
    line = purchases['lines'][0]
    assert a.put(root+'/recipe-ingredients/'+line['id']+'/purchase',json={'expected_revision':line['revision'],
        'ingredient_id':line['ingredient_id'],'quantity':'200','unit':'g','confirmed':False}).status_code == 200
    unresolved = a.get(url).json()
    assert unresolved['inputs'] == [] and [(row['code'],row['quantity']) for row in unresolved['missing']] == [('UNRESOLVED',None)]


def test_plan_outcomes_list_every_event_with_its_current_record(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    assert {(row['event_id'],row['revision'],row['closed'],row['consumed_quantity']) for row in a.get(path+'/outcomes').json()} == {
        (meal['event_id'],0,False,'0') for meal in plan['meals']}
    completed(a,root,batch(plan,stock))
    food = a.get(root+'/cooking/finished-food').json()[0]
    dinner,lunch = plan['meals'][0]['event_id'],plan['meals'][1]['event_id']
    assert a.post(root+f'/meal-events/{dinner}/consumption',json={'client_operation_id':str(uuid4()),'food_id':food['id'],
        'expected_revision':food['revision'],'expected_outcome_revision':0,'quantity':'1.5','at':'2027-01-04T18:00:00Z'}).status_code == 201
    listed = {row['event_id']:row for row in a.get(path+'/outcomes').json()}
    for event in (dinner,lunch):
        assert listed[event] == a.get(root+f'/meal-events/{event}/outcome').json()
    assert listed[dinner]['closed'] and listed[dinner]['consumed_quantity'] == '1.5'


def test_batch_without_recorded_stock_is_explicit_and_leaves_inputs_and_nutrition_unknown(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    body = {**batch(plan,stock),'inputs':[]}
    assert a.post(root+'/cooking/batches',json=body).status_code == 422
    assert a.post(root+'/cooking/batches',json={**batch(plan,stock),'inputs_unrecorded':True}).status_code == 422
    unknown = {**body,'inputs_unrecorded':True,'output':{**body['output'],'storage_confirmed':False}}
    refused = a.post(root+'/cooking/batches',json=unknown)
    assert refused.status_code == 409 and refused.json()['error']['params']['reasons'] == ['STORAGE_UNCONFIRMED']
    body['inputs_unrecorded'] = True
    done = completed(a,root,body)
    assert completed(a,root,body) == done
    assert a.get(root+'/lots').json()[0]['quantity'] == '1000'
    record = a.get(root+'/cooking/batches').json()[0]
    assert record['input_snapshot'] == [] and record['nutrition']['status'] == 'unknown' and record['nutrition']['unrecorded_inputs']
    assert not all_items(recalc(a,path))
    food = a.get(root+'/cooking/finished-food').json()[0]
    changed = {'client_operation_id':str(uuid4()),'expected_revision':food['revision'],'action':'quarantine','reason':'Synthetic doubt'}
    food = a.put(root+'/cooking/finished-food/'+food['id'],json=changed).json()
    released = a.put(root+'/cooking/finished-food/'+food['id'],json={**changed,'client_operation_id':str(uuid4()),'expected_revision':food['revision'],'action':'release'})
    assert released.status_code == 200 and released.json()['status'] == 'available'


def test_manual_meal_without_recorded_stock_has_unknown_nutrition(imports_api):
    root,_,_,_,a = setup(imports_api)
    created = a.post(root+'/plans',json={'week_start':'2027-01-11','meals':[{'local_date':'2027-01-11','slot':'dinner','production_key':'own',
        'manual_title':'Synthetic own dish','diners':[{'guest_key':'solo','portions':'2'}]}]})
    assert created.status_code == 201,created.text
    plan = created.json()
    production = plan['meals'][0]['production_id']
    revision = next(row for row in a.get(root+'/productions').json() if row['id'] == production)['revision']
    body = {**batch({'meals':[{'production_id':production}],'_production_revision':revision},{'id':str(uuid4()),'revision':1},'2'),'inputs':[],'inputs_unrecorded':True}
    completed(a,root,body)
    record = next(row for row in a.get(root+'/cooking/batches').json() if row['production_id'] == production)
    assert record['nutrition']['status'] == 'unknown'
    definition = {**body,'client_operation_id':str(uuid4()),'component_version_id':str(uuid4()),'unit':'g'}
    definition.pop('production_id')
    assert a.post(root+'/cooking/batches',json=definition).status_code == 422

"""Synthetic tracked occupancy joins current stock and future preparation."""
from datetime import datetime,timedelta,timezone
from uuid import uuid4
import pytest
from test_imports import imports_api
from test_accounts import client
from test_cooking_release import ready
from test_actual_cooking import batch,completed


def physical_setup(imports_api,quantity='2.5',solver='reference'):
    _,_,_,app,a = imports_api
    root,plan,_,timing,stock = ready(imports_api)
    app.state.clock = lambda: datetime(2027,1,3,15,tzinfo=timezone.utc)
    a = client(app,'a')
    room = a.post(root+'/kitchen/storage',json={'name':'Synthetic physical cold budget','capacity':'900','unit':'ml',
        'confirmed':True,'states':['chilled'],'capabilities_confirmed':True,'capabilities_rule_source':'Synthetic reviewed cold location'}).json()
    plan['_production_revision'] = next(row for row in a.get(root+'/productions').json() if row['id'] == plan['meals'][0]['production_id'])['revision']
    body = batch(plan,stock,quantity=quantity,used='300')
    body['storage'] = {'storage_id':room['id'],'space_quantity':'600','unit':'ml','state':'chilled',
        'since':'2027-01-03T11:00:00Z','reviewed':True,'rule_source':'Synthetic reviewed physical container'}
    done = completed(a,root,body)
    timing['expected_revision'] = 2
    timing['solver'] = solver
    timing['solver_time_limit_seconds'] = 2
    second = next(row for row in timing['handling'] if row['production_id'] == plan['meals'][1]['production_id'])
    second.update(storage_not_required_confirmed=False,storage_id=room['id'],storage_quantity='400',storage_unit='ml',storage_state='chilled')
    response = a.put(root+'/plans/'+plan['id']+'/timing',json=timing)
    assert response.status_code == 200,response.text
    return root,plan,room,done,a


@pytest.mark.parametrize('solver',['reference','cp_sat'])
def test_actual_leftovers_and_planned_output_share_capacity_until_real_or_future_use(imports_api,solver):
    if solver == 'cp_sat':
        pytest.importorskip('ortools')
    root,plan,room,done,a = physical_setup(imports_api,solver=solver)
    path = root+'/plans/'+plan['id']
    blocked = a.get(path+'/schedule')
    assert blocked.status_code == 200,blocked.text
    blocked = blocked.json()
    assert not blocked['can_approve'] and not blocked['steps']
    assert 'STORAGE_CAPACITY' in {row['reason'] for row in blocked['conflicts']}
    assert blocked['actual_storage_allocations'] and blocked['actual_storage_allocations'][0]['output_id'] == done['food_id']
    # Record actual disposal of the unassigned excess. The fixed container stays
    # occupied until its remaining 1.5 servings are used at Monday's future meal.
    food = a.get(root+'/cooking/finished-food').json()[0]
    response = a.put(root+'/cooking/finished-food/'+food['id'],json={'client_operation_id':str(uuid4()),
        'expected_revision':food['revision'],'action':'discard','quantity':'1','reason':'Synthetic disposed excess'})
    assert response.status_code == 200,response.text
    checked = a.get(path+'/schedule').json()
    assert checked['can_approve'],checked['conflicts']
    assert all(row['production_id'] != plan['meals'][0]['production_id'] for row in checked['steps'])
    assert checked['actual_storage_allocations'][-1]['end'].startswith('2027-01-04T13:00:00.000001')
    response = a.post(path+'/cooking-release',json={'expected_revision':plan['revision'],'input_digest':checked['input_digest']})
    assert response.status_code == 200,response.text
    assert response.json()['current']
    placement = a.get(root+'/cooking/placements').json()[0]
    body = {key:value for key,value in placement.items() if key in ('storage_id','space_quantity','unit','state','since','quantity_mode','not_required_confirmed','reviewed','rule_source')}
    body.update(client_operation_id=str(uuid4()),expected_revision=placement['revision'],space_quantity='650')
    response = a.put(root+'/cooking/batches/'+done['id']+'/placement',json=body)
    assert response.status_code == 200,response.text
    assert a.put(root+'/cooking/batches/'+done['id']+'/placement',json=body).json() == response.json()
    assert not a.get(path+'/cooking-release').json()['current']
    assert a.get(root+'/cooking/finished-food').json()[0]['quantity'] == '1.5'


def test_explicit_clock_prevents_past_release_and_expires_completed_approval_without_consuming_stock(imports_api):
    _,_,_,app,a = imports_api
    root,plan,_,_,stock = ready(imports_api)
    path = root+'/plans/'+plan['id']
    checked = a.get(path+'/schedule').json()
    body = {'expected_revision':plan['revision'],'input_digest':checked['input_digest']}
    approved = a.post(path+'/cooking-release',json=body)
    assert approved.status_code == 200 and approved.json()['current']
    app.state.clock = lambda: datetime(2027,1,6,12,tzinfo=timezone.utc)
    a = client(app,'a')
    historical = a.get(path+'/cooking-release')
    assert historical.status_code == 200,historical.text
    assert not historical.json()['current']
    repeated = a.post(path+'/cooking-release',json=body)
    assert repeated.status_code == 200 and repeated.json()['id'] == approved.json()['id'] and not repeated.json()['current']
    past = a.get(path+'/schedule').json()
    assert not past['can_approve'] and not past['steps']
    assert 'SCHEDULE_IN_PAST' in {row['reason'] for row in past['conflicts']}
    assert a.get(root+'/lots').json()[0]['quantity'] == stock['quantity']


def test_placement_scope_units_revisions_and_audit_are_explicit(imports_api):
    _,_,ids,app,_ = imports_api
    root,plan,_,done,a = physical_setup(imports_api)
    placement = a.get(root+'/cooking/placements').json()[0]
    path = root+'/cooking/batches/'+done['id']+'/placement'
    fields = {key:value for key,value in placement.items() if key in ('storage_id','space_quantity','unit','state','since','quantity_mode','not_required_confirmed','reviewed','rule_source')}
    body = {**fields,'client_operation_id':str(uuid4()),'expected_revision':placement['revision']}
    c = client(app,'c')
    other = f'/api/v1/households/{ids["y"]}'
    assert c.put(other+'/cooking/batches/'+done['id']+'/placement',json=body).status_code == 404
    assert c.get(other+'/cooking/batches/'+done['id']+'/placement/history').status_code == 404
    foreign = c.post(other+'/kitchen/storage',json={'name':'Other physical space','capacity':'1000','unit':'ml','confirmed':True}).json()
    assert a.put(path,json={**body,'storage_id':foreign['id']}).status_code == 404
    assert a.put(path,json={**body,'expected_revision':99}).status_code == 409
    assert a.put(path,json={**body,'since':'2027-01-04T10:00:00Z'}).status_code == 422
    incompatible = a.put(path,json={**body,'unit':'g'})
    assert incompatible.status_code == 409 and incompatible.json()['error']['params']['reason'] == 'STORAGE_UNIT_UNCONFIRMED'
    revised = a.put(path,json={**body,'quantity_mode':'linear_remaining'})
    assert revised.status_code == 200,revised.text
    assert a.put(path,json={**body,'quantity_mode':'linear_remaining'}).json() == revised.json()
    history = a.get(path+'/history').json()
    assert len(history) == 2 and history[0]['before'] is None
    assert history[0]['after']['quantity_mode'] == 'fixed' and history[1]['after'] == revised.json()
    # The explicitly reviewed proportional footprint frees only forecast space,
    # never the remaining physical servings themselves.
    checked = a.get(root+'/plans/'+plan['id']+'/schedule').json()
    assert checked['can_approve'],checked['conflicts']
    assert a.get(root+'/cooking/finished-food').json()[0]['quantity'] == '2.5'


def test_actual_component_stock_releases_space_by_ready_boundary_without_new_raw_expansion(imports_api):
    from test_inventory import component
    from test_shopping_api import recalc,all_items
    _,_,_,app,a = imports_api
    root,plan,_,_,stock = ready(imports_api)
    app.state.clock = lambda: datetime(2027,1,3,15,tzinfo=timezone.utc)
    a = client(app,'a')
    definition = component(a,root,stock['ingredient_id'])
    recipe_id = next(card['id'] for card in a.get(root+'/recipes').json()['items'] if card['title'] == plan['meals'][0]['title'])
    line = a.get(root+'/recipes/'+recipe_id+'/purchases').json()['lines'][0]
    response = a.put(root+'/recipe-ingredients/'+line['id']+'/purchase',json={'expected_revision':line['revision'],
        'component_version_id':definition['id'],'quantity':'100','unit':'g','confirmed':True})
    assert response.status_code == 200,response.text
    version = plan['meals'][0]['recipe_version_id']
    profile = a.get(root+'/recipe-versions/'+version+'/workflow').json()
    review = {key:value for key,value in profile.items() if key not in ('revision','recipe_version_id','needs_review')}
    review['expected_revision'] = profile['revision']
    assert a.put(root+'/recipe-versions/'+version+'/workflow',json=review).status_code == 200
    room = a.post(root+'/kitchen/storage',json={'name':'Component container','capacity':'100','unit':'ml','confirmed':True,
        'states':['chilled'],'capabilities_confirmed':True,'capabilities_rule_source':'Synthetic reviewed cold space'}).json()
    plan['_production_revision'] = 1
    body = batch(plan,stock,quantity='300',used='360')
    body.pop('production_id')
    body.update(component_version_id=definition['id'],expected_revision=definition['revision'],unit='g')
    body['storage'] = {'storage_id':room['id'],'space_quantity':'100','unit':'ml','state':'chilled',
        'since':'2027-01-03T11:00:00Z','reviewed':True,'rule_source':'Synthetic fixed component container'}
    done = completed(a,root,body)
    path = root+'/plans/'+plan['id']
    checked = a.get(path+'/schedule').json()
    assert checked['can_approve'],checked['conflicts']
    assert checked['actual_storage_allocations'][-1]['end'] == max(step['end'] for step in checked['steps'])
    assert checked['actual_storage_allocations'][0]['quantity'] == '100'
    shopping = recalc(a,path)
    assert shopping['components'][0]['stock_qty'] == '300' and shopping['components'][0]['residual_qty'] == '0'
    assert not all_items(shopping)
    lots = a.get(root+'/lots').json()
    assert next(row for row in lots if row['id'] == stock['id'])['quantity'] == '640'
    assert next(row for row in lots if row['id'] == done['lot_id'])['quantity'] == '300'
    # A missing gram now requires actual component preparation; a reviewed
    # recipe workflow alone cannot invent the absent component operation.
    source = next(row for row in lots if row['id'] == done['lot_id'])
    recount = {key:value for key,value in source.items() if key not in ('id','revision','label','reserved_qty','reservation_unit','reservations')}
    recount.update(expected_revision=source['revision'],quantity='299')
    assert a.put(root+'/lots/'+source['id'],json=recount).status_code == 200
    incomplete = a.get(path+'/schedule').json()
    assert not incomplete['can_approve'] and 'COMPONENT_WORKFLOW_UNREVIEWED' in {row['reason'] for row in incomplete['conflicts']}


def test_untracked_incoming_stock_invalidates_free_budget_but_a_decrease_is_conservative(imports_api):
    from test_shopping_api import add_stock
    root,plan,room,_,a = physical_setup(imports_api,quantity='1.5')
    path = root+'/plans/'+plan['id']
    checked = a.get(path+'/schedule').json()
    assert checked['can_approve'],checked['conflicts']
    raw = next(row for row in a.get(root+'/lots').json() if row['ingredient_id'])
    incoming = add_stock(a,root,raw['ingredient_id'],'100')
    changed = a.get(root+'/kitchen').json()['storages'][0]
    assert not changed['confirmed'] and changed['capacity'] == room['capacity']
    blocked = a.get(path+'/schedule').json()
    assert not blocked['can_approve'] and 'STORAGE_CAPACITY_UNKNOWN' in {row['reason'] for row in blocked['conflicts']}
    review = {key:value for key,value in changed.items() if key not in ('id','revision')}
    review.update(expected_revision=changed['revision'],confirmed=True)
    assert a.put(root+'/kitchen/storage/'+room['id'],json=review).status_code == 200
    current = a.get(path+'/schedule').json()
    assert current['can_approve'],current['conflicts']
    body = {key:value for key,value in incoming.items() if key not in ('id','revision','label','reserved_qty','reservation_unit','reservations')}
    body.update(expected_revision=incoming['revision'],quantity='90')
    assert a.put(root+'/lots/'+incoming['id'],json=body).status_code == 200
    assert a.get(root+'/kitchen').json()['storages'][0]['confirmed']


def test_canonical_component_output_ignores_forged_provenance_and_has_household_fk(imports_api):
    import pytest
    from sqlalchemy import update
    from sqlalchemy.orm import Session
    from sqlalchemy.exc import IntegrityError
    from uuid import UUID
    from app.modules.planner.actual_models import CookingBatch
    from test_actual_cooking import setup
    from test_inventory import component,ingredient
    from test_shopping_api import add_stock
    _,engine,ids,app,_ = imports_api
    root,_,plan,stock,a = setup(imports_api)
    definition = component(a,root,stock['ingredient_id'])
    body = batch(plan,stock,quantity='200',used='240')
    body.pop('production_id')
    body.update(component_version_id=definition['id'],expected_revision=definition['revision'],unit='g')
    done = completed(a,root,body)
    fake = a.post(root+'/lots',json={'component_version_id':definition['id'],'quantity':'999','unit':'g',
        'available_at':'2027-01-03T11:00:00Z','prepared_at':'2027-01-03T10:00:00Z',
        'deadline_policy':'not_required','storage_confirmed':True,'rule_source':'Synthetic manually entered stock',
        'provenance':{'cooking_batch_id':done['id']}})
    assert fake.status_code == 201,fake.text
    placement = a.get(root+'/cooking/placements').json()[0]
    assert placement['lot_id'] == done['lot_id'] and placement['lot_id'] != fake.json()['id']
    assert placement['remaining_quantity'] == '200'
    c = client(app,'c')
    other = f'/api/v1/households/{ids["y"]}'
    foreign = add_stock(c,other,ingredient(c,other)['id'],'100')
    with pytest.raises(IntegrityError) as error,Session(engine) as db,db.begin():
        db.execute(update(CookingBatch).where(CookingBatch.id == UUID(done['id'])).values(output_lot_id=UUID(foreign['id'])))
    assert error.value.orig.diag.constraint_name == 'fk_cooking_batch_output_lot'
    records = a.get(root+'/cooking/batches').json()
    assert records[0]['output_lot_id'] == done['lot_id']


def test_legacy_actual_outputs_backfill_only_from_operations_and_require_budget_review(imports_api):
    import os,subprocess,sys
    from pathlib import Path
    from sqlalchemy.orm import Session
    from uuid import UUID
    from conftest import migrate
    from app.modules.planner.actual_models import CookingBatch
    from test_actual_cooking import setup
    settings,engine,_,_,_ = imports_api
    root,path,plan,stock,a = setup(imports_api)
    room = a.post(root+'/kitchen/storage',json={'name':'Legacy reviewed free budget','capacity':'900','unit':'ml','confirmed':True}).json()
    body = batch(plan,stock)
    body.pop('storage')
    done = completed(a,root,body)
    assert a.get(root+'/kitchen').json()['storages'][0]['confirmed']
    environment = {'PATH':os.defpath,'POSTGRES_HOST':settings.host,'POSTGRES_PORT':str(settings.port),
        'POSTGRES_USER':settings.user,'POSTGRES_DB':settings.db,'POSTGRES_PASSWORD':'synthetic'}
    subprocess.run([sys.executable,'-m','alembic','downgrade','0017'],cwd=Path(__file__).resolve().parents[1],
        env=environment,check=True,capture_output=True)
    migrate(settings)
    with Session(engine) as db:
        row = db.get(CookingBatch,UUID(done['id']))
        assert str(row.output_food_id) == done['food_id'] and row.output_lot_id is None
    changed = a.get(root+'/kitchen').json()['storages'][0]
    assert changed['capacity'] == room['capacity'] and not changed['confirmed'] and changed['revision'] == room['revision']+1
    assert a.get(root+'/cooking/placements').json() == []
    assert a.get(root+'/cooking/finished-food').json()[0]['quantity'] == '3'
    checked = a.get(path+'/schedule').json()
    assert not checked['can_approve'] and 'ACTUAL_STORAGE_UNREVIEWED' in {row['reason'] for row in checked['conflicts']}
    assert len([row for row in checked['conflicts'] if row['reason'] == 'ACTUAL_STORAGE_UNREVIEWED' and row['subject_id'] == done['id']]) == 1


def test_frozen_inventory_is_not_purchase_credit_until_its_thaw_is_reviewed(imports_api):
    from test_actual_cooking import setup
    from test_shopping_api import recalc,all_items
    root,path,_,stock,a = setup(imports_api)
    body = {key:value for key,value in stock.items() if key not in ('id','revision','label','reserved_qty','reservation_unit','reservations')}
    body.update(expected_revision=stock['revision'],prepared_at='2027-01-03T00:00:00Z',cooled_at='2027-01-03T01:00:00Z',
        frozen_at='2027-01-03T02:00:00Z',available_at='2027-01-03T03:00:00Z',provenance={'freezing_suitable':'confirmed'})
    response = a.put(root+'/lots/'+stock['id'],json=body)
    assert response.status_code == 200,response.text
    frozen = response.json()
    blocked = recalc(a,path)
    assert all_items(blocked)[0]['required_qty'] == '600' and all_items(blocked)[0]['stock_qty'] == '0'
    assert 'LOT_THAW_UNREVIEWED' in {row['code'] for row in blocked['conflicts']}
    body.update(expected_revision=frozen['revision'],available_at='2027-01-03T04:00:00Z',thawed_at='2027-01-03T04:00:00Z',
        provenance={'freezing_suitable':'confirmed','thawing':'confirmed'})
    assert a.put(root+'/lots/'+stock['id'],json=body).status_code == 200
    ready = recalc(a,path)
    assert all_items(ready)[0]['required_qty'] == '0' and all_items(ready)[0]['stock_qty'] == '600'
    assert a.get(root+'/lots').json()[0]['quantity'] == '1000'


def test_carry_over_picker_keeps_cooked_leftovers_after_their_meal_leaves_every_current_plan(imports_api):
    from sqlalchemy import update
    from sqlalchemy.orm import Session
    from app.modules.plans.models import Plan
    _,engine,_,_,_ = imports_api
    root,plan,_,done,a = physical_setup(imports_api)
    first = plan['meals'][0]['production_id']
    listed = {row['id']: row for row in a.get(root+'/productions').json()}
    assert listed[first]['in_current_plan'] and listed[first]['remaining_portions'] == '2.5'
    with Session(engine) as db:
        db.execute(update(Plan).where(Plan.id == plan['id']).values(state='superseded'))
        db.commit()
    after = {row['id']: row for row in a.get(root+'/productions').json()}
    assert set(after) == {first}  # only food that physically exists remains offered
    row = after[first]
    assert not row['in_current_plan'] and row['remaining_portions'] == '2.5' and row['first_consumption'] == '2027-01-03'
    food = a.get(root+'/cooking/finished-food').json()[0]
    assert a.put(root+'/cooking/finished-food/'+food['id'],json={'client_operation_id':str(uuid4()),'expected_revision':food['revision'],
        'action':'discard','quantity':'2.5','reason':'Synthetic fully disposed leftover'}).status_code == 200
    assert a.get(root+'/productions').json() == []


def test_clock_delayed_replanning_keeps_the_approved_timeline_and_approval_names_its_schedule(imports_api):
    _,_,_,app,a = imports_api
    root,plan,_,_,_ = ready(imports_api)
    path = root+'/plans/'+plan['id']
    checked = a.get(path+'/schedule').json()
    assert checked['can_approve'] and checked['release_id'] is None and checked['matches_release'] is None and checked['schedule_digest']
    stale = {'expected_revision':plan['revision'],'input_digest':checked['input_digest'],'schedule_digest':'0'*64}
    mismatch = a.post(path+'/cooking-release',json=stale)
    assert mismatch.status_code == 409 and mismatch.json()['error']['code'] == 'SCHEDULE_CHANGED'
    assert a.get(path+'/cooking-release').json() is None
    approved = a.post(path+'/cooking-release',json={**stale,'schedule_digest':checked['schedule_digest']})
    assert approved.status_code == 200,approved.text
    release = approved.json()
    assert release['current'] and release['sequence'] == 1 and release['schedule_digest'] == checked['schedule_digest']
    first = min(datetime.fromisoformat(row['start']) for row in checked['steps'])
    last = max(datetime.fromisoformat(row['end']) for row in checked['steps'])
    assert last - first >= timedelta(minutes=20)
    # Halfway through the first step the work cannot be moved later without
    # breaking the approved cook and equipment commitments.
    app.state.clock = lambda: first + timedelta(minutes=5)
    a = client(app,'a')
    later = a.get(path+'/schedule').json()
    assert later['can_approve'],later['conflicts']
    assert later['steps'] == checked['steps'] and later['schedule_digest'] == checked['schedule_digest']
    assert later['release_id'] == release['id'] and later['matches_release'] is True
    assert a.get(path+'/cooking-release').json()['current']
    # A replan caused by changed inputs is a different selected timeline and
    # no longer commits to (or is mistaken for) the older approval.
    storage = a.post(root+'/kitchen/storage',json={'name':'Unrelated synthetic space','capacity':'10','unit':'l','confirmed':True}).json()
    assert storage['id']
    changed = a.get(path+'/schedule').json()
    assert changed['release_id'] is None and changed['matches_release'] is None
    assert not a.get(path+'/cooking-release').json()['current']
    assert a.get(path+'/cooking-release').json()['schedule_digest'] == release['schedule_digest']
    # After the last approved step the old approval is historical and cannot pin anything.
    app.state.clock = lambda: last + timedelta(minutes=1)
    a = client(app,'a')
    assert a.get(path+'/schedule').json()['release_id'] is None

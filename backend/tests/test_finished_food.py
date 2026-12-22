"""Synthetic immutable lifecycle audit and physical disposal acceptance."""
from uuid import uuid4
from test_imports import imports_api
from test_accounts import client
from test_actual_cooking import setup,batch,completed
from test_shopping_api import recalc,all_items


def change(a,root,food,**fields):
    body = {'client_operation_id':str(uuid4()),'expected_revision':food['revision'],'action':'storage',
        'reason':'Synthetic explicit lifecycle fact',**fields}
    response = a.put(root+'/cooking/finished-food/'+food['id'],json=body)
    return response,body


def test_frozen_remaining_food_requires_actual_thaw_and_never_resets_preparation(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    completed(a,root,batch(plan,stock))
    food = a.get(root+'/cooking/finished-food').json()[0]
    original = food['history']
    frozen = {**original,'available_at':'2027-01-03T12:00:00Z','cooled_at':'2027-01-03T12:00:00Z',
        'frozen_at':'2027-01-03T13:00:00Z','freezing_suitable':True}
    response,body = change(a,root,food,history=frozen)
    assert response.status_code == 200,response.text
    food = response.json()
    assert a.put(root+'/cooking/finished-food/'+food['id'],json=body).json() == food
    # Planned frozen food is neither bought again nor edible before its thaw.
    assert not all_items(recalc(a,path))
    eaten = a.post(root+'/meal-events/'+plan['meals'][1]['event_id']+'/consumption',json={'client_operation_id':str(uuid4()),'food_id':food['id'],
        'expected_revision':food['revision'],'expected_outcome_revision':0,'quantity':'1','at':'2027-01-05T08:00:00Z'})
    assert eaten.status_code == 409 and eaten.json()['error']['params']['reasons'] == ['INPUT_NOT_THAWED']
    thawed = {**food['history'],'available_at':'2027-01-05T09:00:00Z','thawed_at':'2027-01-05T09:00:00Z','thawing_confirmed':True}
    response,_ = change(a,root,food,history=thawed)
    assert response.status_code == 200,response.text
    food = response.json()
    assert food['history']['prepared_at'] == original['prepared_at']
    before_meal = a.get(root+'/meal-events/'+plan['meals'][0]['event_id']+'/outcome').json()
    assert not before_meal['closed'] and before_meal['consumed_quantity'] == '0'
    history = a.get(root+'/cooking/finished-food/'+food['id']+'/history').json()
    assert len(history) == 2
    assert history[0]['before']['history'] == original
    assert history[-1]['after'] == food
    # The thaw covers that day's lunch, but not Monday's earlier dinner.
    assert all_items(recalc(a,path))[0]['gross_qty'] == '400'


def test_disposal_has_a_quantity_audit_and_cannot_restore_food_or_purchase_credit(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    completed(a,root,batch(plan,stock))
    food = a.get(root+'/cooking/finished-food').json()[0]
    response,body = change(a,root,food,action='discard')
    assert response.status_code == 200,response.text
    disposed = response.json()
    assert disposed['quantity'] == '0' and disposed['status'] == 'discarded'
    assert a.put(root+'/cooking/finished-food/'+food['id'],json=body).json() == disposed
    history = a.get(root+'/cooking/finished-food/'+food['id']+'/history').json()
    assert len(history) == 1 and history[0]['before']['quantity'] == '3' and history[0]['after']['quantity'] == '0'
    refused,_ = change(a,root,disposed,action='release')
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'ACTUAL_FOOD_TERMINAL'
    assert all_items(recalc(a,path))[0]['gross_qty'] == '600'
    assert a.get(root+'/lots').json()[0]['quantity'] == '400'


def test_history_changes_preserve_exclusive_deadlines_transitions_scope_and_revisions(imports_api):
    _,_,ids,app,_ = imports_api
    root,_,plan,stock,a = setup(imports_api)
    body = batch(plan,stock)
    body['output'].update(deadline_policy='exclusive',use_by='2027-01-05T12:00:00Z')
    completed(a,root,body)
    food = a.get(root+'/cooking/finished-food').json()[0]
    extended = {**food['history'],'use_by':'2027-01-06T12:00:00Z'}
    refused,_ = change(a,root,food,history=extended)
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'ACTUAL_SAFETY_CONFLICT'
    reset = {**food['history'],'prepared_at':'2027-01-04T10:00:00Z'}
    refused,_ = change(a,root,food,history=reset)
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'LOT_PROVENANCE_IMMUTABLE'
    future = {**food['history'],'opened_at':'2028-01-01T10:00:00Z'}
    refused,_ = change(a,root,food,history=future)
    assert refused.status_code == 422
    c = client(app,'c')
    assert c.get(root+'/cooking/finished-food/'+food['id']+'/history').status_code == 404
    refused,_ = change(c,f'/api/v1/households/{ids["y"]}',food,action='quarantine')
    assert refused.status_code == 404
    response,body = change(a,root,food,action='quarantine')
    assert response.status_code == 200,response.text
    stale,_ = change(a,root,food,action='discard')
    assert stale.status_code == 409
    changed = {**body,'action':'discard'}
    refused = a.put(root+'/cooking/finished-food/'+food['id'],json=changed)
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'OPERATION_ID_REUSED'


def test_late_fresh_consumption_uses_history_at_actual_instant_before_later_freezing(imports_api):
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from app.modules.planner.actual_models import MealConsumption
    _,engine,_,_,_ = imports_api
    root,_,plan,stock,a = setup(imports_api)
    completed(a,root,batch(plan,stock))
    food = a.get(root+'/cooking/finished-food').json()[0]
    frozen = {**food['history'],'available_at':'2027-01-03T12:00:00Z','cooled_at':'2027-01-03T12:00:00Z',
        'frozen_at':'2027-01-03T13:00:00Z','freezing_suitable':True}
    response,_ = change(a,root,food,history=frozen)
    assert response.status_code == 200,response.text
    food = response.json()
    event = plan['meals'][0]['event_id']
    response = a.post(root+'/meal-events/'+event+'/consumption',json={'client_operation_id':str(uuid4()),
        'food_id':food['id'],'expected_revision':food['revision'],'expected_outcome_revision':0,
        'quantity':'1','at':'2027-01-03T11:30:00Z','close_meal':False})
    assert response.status_code == 201,response.text
    assert response.json()['consumed_quantity'] == '1' and not response.json()['closed']
    assert a.get(root+'/cooking/finished-food').json()[0]['quantity'] == '2'
    with Session(engine) as db:
        recorded = db.scalar(select(MealConsumption))
        assert recorded.snapshot['history']['frozen_at'] is None
        assert recorded.snapshot['recorded_history']['frozen_at'] is not None
        assert recorded.snapshot['history']['prepared_at'] == food['history']['prepared_at']


def test_partial_disposal_retains_only_actual_remaining_food_and_rejects_excess(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    completed(a,root,batch(plan,stock))
    food = a.get(root+'/cooking/finished-food').json()[0]
    response,body = change(a,root,food,action='discard',quantity='0.625')
    assert response.status_code == 200,response.text
    left = response.json()
    assert left['quantity'] == '2.375' and left['status'] == 'available'
    assert a.put(root+'/cooking/finished-food/'+food['id'],json=body).json() == left
    assert all_items(recalc(a,path))[0]['gross_qty'] == '125'
    history = a.get(root+'/cooking/finished-food/'+food['id']+'/history').json()
    assert history[0]['action'] == 'discard' and history[0]['before']['quantity'] == '3'
    refused,_ = change(a,root,left,action='discard',quantity='3')
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'ACTUAL_FOOD_UNAVAILABLE'
    assert a.get(root+'/cooking/finished-food').json()[0]['quantity'] == '2.375'


def test_actual_component_lot_edits_cannot_erase_a_recorded_freeze(imports_api):
    from test_inventory import component
    root,_,plan,stock,a = setup(imports_api)
    definition = component(a,root,stock['ingredient_id'])
    body = batch(plan,stock,'750','960')
    body.pop('production_id')
    body.update(component_version_id=definition['id'],expected_revision=definition['revision'],unit='g')
    body.pop('storage')  # Unknown physical freezer capacity stays unreviewed.
    body['output'].update(available_at='2027-01-03T12:00:00Z',cooled_at='2027-01-03T12:00:00Z',
        frozen_at='2027-01-03T13:00:00Z',freezing_suitable=True)
    done = completed(a,root,body)
    lot = next(row for row in a.get(root+'/lots').json() if row['id'] == done['lot_id'])
    update = {key:value for key,value in lot.items() if key not in ('id','revision','label','reserved_qty','reservation_unit','reservations')}
    update.update(expected_revision=lot['revision'],frozen_at=None)
    refused = a.put(root+'/lots/'+lot['id'],json=update)
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'LOT_PROVENANCE_IMMUTABLE'
    assert next(row for row in a.get(root+'/lots').json() if row['id'] == lot['id'])['frozen_at'] == lot['frozen_at']


def test_legacy_and_initial_actual_freeze_provenance_both_require_explicit_review():
    from datetime import datetime,timezone
    from types import SimpleNamespace
    from app.modules.planner.actual import lot_history
    from app.modules.planner.safety import validate,Consumption
    from uuid import uuid4
    at = lambda hour: datetime(2027,1,3,hour,tzinfo=timezone.utc)
    row = SimpleNamespace(id=uuid4(),available_at=at(10),deadline_policy='not_required',use_by=None,
        rule_source='Synthetic reviewed thaw',storage_confirmed=True,prepared_at=at(6),opened_at=None,
        cooled_at=at(7),frozen_at=at(8),thawed_at=at(9))
    for provenance in ({'freezing_suitable':'confirmed','thawing':'confirmed'},
                       {'freezing_suitable':'true','thawing_confirmed':'true'}):
        row.provenance = provenance
        history = lot_history(row)
        assert not validate((history,),(Consumption('actual',at(11),(history.id,)),))
    row.provenance = {'freezing_suitable':'yes','thawing':'yes'}
    history = lot_history(row)
    assert {'FREEZING_SUITABILITY','THAWING_UNCONFIRMED'} <= {issue.reason for issue in validate((history,),())}


def freezable(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    body = batch(plan,stock)
    body['output'].update(deadline_policy='exclusive',use_by='2027-01-04T11:00:00Z')
    completed(a,root,body)
    food = a.get(root+'/cooking/finished-food').json()[0]
    # Frozen with 22 hours left; the original deadline then passes in the freezer.
    response,_ = change(a,root,food,history={**food['history'],'available_at':'2027-01-03T13:00:00Z','cooled_at':'2027-01-03T13:00:00Z',
        'frozen_at':'2027-01-03T13:00:00Z','freezing_suitable':True})
    assert response.status_code == 200,response.text
    return root,path,plan,a,response.json()


def test_freezing_pauses_the_deadline_and_thawing_resumes_only_the_time_left(imports_api):
    root,_,plan,a,food = freezable(imports_api)
    assert food['history']['use_by'] == '2027-01-04T11:00:00Z'
    # Freezing alone never moves the deadline.
    refused,_ = change(a,root,food,history={**food['history'],'use_by':'2027-01-20T00:00:00Z'})
    assert refused.status_code == 409 and refused.json()['error']['params']['reasons'] == ['DEADLINE_EXTENSION']
    thaw = {**food['history'],'available_at':'2027-01-05T15:00:00Z','thawed_at':'2027-01-05T15:00:00Z','thawing_confirmed':True}
    for deadline in ('2027-01-06T13:00:01Z',None):
        refused,_ = change(a,root,food,history={**thaw,'use_by':deadline,'deadline_policy':'exclusive' if deadline else 'not_required'})
        assert refused.status_code == 409 and refused.json()['error']['params']['reasons'] == ['DEADLINE_EXTENSION']
    stale,_ = change(a,root,food,history=thaw)
    assert stale.status_code == 409 and 'THAWING' in stale.json()['error']['params']['reasons']
    response,_ = change(a,root,food,history={**thaw,'use_by':'2027-01-06T13:00:00Z'})
    assert response.status_code == 200,response.text
    food = response.json()
    again,_ = change(a,root,food,history={**food['history'],'use_by':'2027-01-06T13:00:01Z'})
    assert again.status_code == 409
    event = plan['meals'][1]['event_id']
    eat = {'client_operation_id':str(uuid4()),'food_id':food['id'],'expected_revision':food['revision'],'expected_outcome_revision':0,'quantity':'1'}
    # Before the thaw the original deadline still applies to a late record.
    for at in ('2027-01-04T12:00:00Z','2027-01-05T12:00:00Z'):
        refused = a.post(root+f'/meal-events/{event}/consumption',json={**eat,'client_operation_id':str(uuid4()),'at':at})
        assert refused.status_code == 409 and 'CONSUMPTION' in refused.json()['error']['params']['reasons']
    response = a.post(root+f'/meal-events/{event}/consumption',json={**eat,'at':'2027-01-06T11:00:00Z'})
    assert response.status_code == 201,response.text
    history = a.get(root+'/cooking/finished-food/'+food['id']+'/history').json()
    assert history[-1]['before']['history']['use_by'] == '2027-01-04T11:00:00Z'


def test_freezing_after_the_deadline_does_not_revive_food(imports_api):
    root,_,plan,stock,a = setup(imports_api)
    body = batch(plan,stock)
    body['output'].update(deadline_policy='exclusive',use_by='2027-01-04T11:00:00Z')
    completed(a,root,body)
    food = a.get(root+'/cooking/finished-food').json()[0]
    refused,_ = change(a,root,food,history={**food['history'],'available_at':'2027-01-04T12:00:00Z','cooled_at':'2027-01-04T12:00:00Z',
        'frozen_at':'2027-01-04T12:00:00Z','freezing_suitable':True})
    assert refused.status_code == 409 and 'FREEZING' in refused.json()['error']['params']['reasons']


def test_input_deadlines_are_paused_with_the_dish(imports_api):
    root,_,plan,stock,a = setup(imports_api)
    edited = {key:value for key,value in stock.items() if key not in ('id','revision','label','reserved_qty','reservation_unit','reservations')}
    stock = a.put(root+'/lots/'+stock['id'],json={**edited,'expected_revision':stock['revision'],'deadline_policy':'exclusive','use_by':'2027-01-04T11:00:00Z'}).json()
    body = batch(plan,stock)
    body['output'].update(deadline_policy='exclusive',use_by='2027-01-04T11:00:00Z')
    completed(a,root,body)
    food = a.get(root+'/cooking/finished-food').json()[0]
    response,_ = change(a,root,food,history={**food['history'],'available_at':'2027-01-05T15:00:00Z','cooled_at':'2027-01-03T13:00:00Z','frozen_at':'2027-01-03T13:00:00Z',
        'thawed_at':'2027-01-05T15:00:00Z','freezing_suitable':True,'thawing_confirmed':True,'use_by':'2027-01-06T13:00:00Z'})
    assert response.status_code == 200,response.text
    assert response.json()['status'] == 'available'


def test_paused_deadline_does_not_bring_ingredients_back_to_the_shopping_list(imports_api):
    root,path,plan,a,food = freezable(imports_api)
    # The original deadline ended on Monday morning; both planned meals stay covered.
    assert not all_items(recalc(a,path))
    # Frozen food set aside as doubtful covers nothing.
    response,_ = change(a,root,food,action='quarantine')
    assert response.status_code == 200,response.text
    assert all_items(recalc(a,path))[0]['gross_qty'] == '600'


def test_food_cooked_during_the_day_covers_that_days_meal_but_no_earlier_day(imports_api):
    root,path,plan,stock,a = setup(imports_api)
    body = batch(plan,stock)
    body.update(prepared_at='2027-01-05T09:00:00Z',completed_at='2027-01-05T10:00:00Z')
    body['output'].update(prepared_at='2027-01-05T09:00:00Z',available_at='2027-01-05T10:00:00Z')
    body['storage']['since'] = '2027-01-05T10:00:00Z'
    completed(a,root,body)
    assert all_items(recalc(a,path))[0]['gross_qty'] == '400'


def test_timeline_relying_on_frozen_food_needs_a_recorded_thaw(imports_api):
    from datetime import datetime,timezone
    from test_cooking_release import ready
    _,_,_,app,a = imports_api
    root,plan,_,_,stock = ready(imports_api)
    plan['_production_revision'] = next(row for row in a.get(root+'/productions').json() if row['id'] == plan['meals'][0]['production_id'])['revision']
    app.state.clock = lambda: datetime(2027,1,3,20,tzinfo=timezone.utc)
    a = client(app,'a')
    completed(a,root,batch(plan,stock,quantity='1.5',used='300'))
    food = a.get(root+'/cooking/finished-food').json()[0]
    def reasons():
        response = a.get(root+'/plans/'+plan['id']+'/schedule')
        assert response.status_code == 200,response.text
        return {row['reason'] for row in response.json()['conflicts']}
    assert 'INPUT_NOT_THAWED' not in reasons()
    response,_ = change(a,root,food,history={**food['history'],'available_at':'2027-01-03T12:00:00Z','cooled_at':'2027-01-03T12:00:00Z',
        'frozen_at':'2027-01-03T12:00:00Z','freezing_suitable':True})
    assert response.status_code == 200,response.text
    assert 'INPUT_NOT_THAWED' in reasons()

"""Synthetic fresh/stored uses retain preparation history and explicit capabilities."""
from decimal import Decimal as D
import pytest
from test_imports import imports_api
from test_cooking_api import prepare
from test_shopping_api import add_stock


def phases(imports_api):
    _, _, _, _, a = imports_api
    root, original, version, _, _ = prepare(imports_api)
    self_id = next(diner['membership_id'] for diner in original['meals'][0]['diners'] if diner['membership_id'] is not None)
    fresh_diners = [{'membership_id':self_id,'portions':'1.5'},{'guest_key':'synthetic-guest','portions':'0.5'}]
    created = a.post(root+'/plans',json={'week_start':'2027-01-04','round_id':original['round_id'],'meals':[
        {'local_date':'2027-01-04','slot':'dinner','production_key':'shared','recipe_version_id':version,'diners':fresh_diners},
        {'local_date':'2027-01-05','slot':'lunch','production_key':'shared','recipe_version_id':version,'diners':[{'membership_id':self_id,'portions':'1'}]}]})
    assert created.status_code == 201, created.text
    plan = created.json()
    plan = a.post(root+'/plans/'+plan['id']+'/confirm',json={'expected_revision':plan['revision']}).json()
    assert plan['state'] == 'confirmed'
    food = a.get(root+'/ingredients').json()[0]
    add_stock(a,root,food['id'],'1000')
    spaces = {}
    for key,capacity,state in [('fridge','1000','chilled'),('freezer','400','frozen')]:
        response = a.post(root+'/kitchen/storage',json={'name':'Synthetic '+key,'capacity':capacity,'unit':'g','confirmed':True,
            'states':[state],'capabilities_confirmed':True,'capabilities_rule_source':'Synthetic reviewed capability'})
        assert response.status_code == 201, response.text
        spaces[key] = response.json()
    profile = {'expected_revision':1,'batch_servings':'3','reviewed':True,'rule_source':'Synthetic reviewed workflow',
               'cuisines':[],'allergens':[],'allergens_reviewed':True,'steps':[
        {'key':'prepare','label':'Synthetic preparation','kind':'active','duration_minutes':10,'active_cooks':1},
        {'key':'cool','label':'Synthetic cooling','kind':'storage','duration_minutes':10,'active_cooks':0,'predecessors':['prepare']},
        {'key':'freeze','label':'Synthetic freezing','kind':'storage','duration_minutes':1,'active_cooks':1,'predecessors':['cool']},
        {'key':'thaw','label':'Synthetic thawing','kind':'storage','duration_minutes':10,'active_cooks':0,'predecessors':['freeze']}]}
    response = a.put(root+'/recipe-versions/'+version+'/workflow',json=profile)
    assert response.status_code == 200, response.text
    production = plan['meals'][0]['production_id']
    assert plan['meals'][1]['production_id'] == production
    fresh,stored = plan['meals']
    timing = {'expected_revision':0,'expected_plan_revision':plan['revision'],
        'productions':[{'production_id':production,'window':{'start':'2027-01-04T12:00:00Z','end':'2027-01-05T12:30:00Z'},
            'step_windows':{'freeze':{'start':'2027-01-04T12:30:00Z','end':'2027-01-04T12:31:00Z'},
                            'thaw':{'start':'2027-01-05T12:00:00Z','end':'2027-01-05T12:10:00Z'}}}],
        'meals':[{'meal_id':fresh['id'],'at':'2027-01-04T12:25:00Z'},{'meal_id':stored['id'],'at':'2027-01-05T12:30:00Z'}],
        'handling':[{'production_id':production,'prepared_step':'prepare','cooled_step':'cool','frozen_step':'freeze','thawed_step':'thaw',
            'cooling_latest_at':'2027-01-04T12:22:00Z','freezing_suitable':True,'thawing_confirmed':True,
            'deadline_policy':'exclusive','use_by':'2027-01-05T13:00:00Z','storage_confirmed':True,
            'rule_source':'Synthetic product-specific storage review','meal_ready_steps':{fresh['id']:'cool',stored['id']:'thaw'},
            'storage_actions':[
                {'storage_id':spaces['fridge']['id'],'quantity':'1000','unit':'g','state':'chilled','quantity_mode':'linear_remaining',
                 'start_step':'prepare','end_step':'freeze','end_boundary':'start'},
                {'storage_id':spaces['freezer']['id'],'quantity':'1000','unit':'g','state':'frozen','quantity_mode':'linear_remaining',
                 'start_step':'freeze','start_boundary':'start','end_step':'thaw','end_boundary':'start'},
                {'storage_id':spaces['fridge']['id'],'quantity':'1000','unit':'g','state':'chilled','quantity_mode':'linear_remaining',
                 'start_step':'thaw','start_boundary':'start'}]}]}
    response = a.put(root+'/plans/'+plan['id']+'/timing',json=timing)
    assert response.status_code == 200, response.text
    for diner in fresh_diners:
        response = a.put(root+'/kitchen/diner-requirements',json={'expected_revision':0,
            'membership_id':diner.get('membership_id'),'guest_key':diner.get('guest_key'),'excluded_allergens':[],'reviewed':True})
        assert response.status_code == 200, response.text
    return root,plan,timing,spaces


@pytest.mark.parametrize('solver',['reference','cp_sat'])
def test_fresh_meal_precedes_thaw_for_other_portions_and_only_remaining_space_is_held(imports_api,solver):
    _, _, _, _, a = imports_api
    if solver == 'cp_sat':
        pytest.importorskip('ortools')
    root,plan,timing,spaces = phases(imports_api)
    if solver == 'cp_sat':
        timing.update(expected_revision=1,solver=solver)
        assert a.put(root+'/plans/'+plan['id']+'/timing',json=timing).status_code == 200
    path = root+'/plans/'+plan['id']
    response = a.get(path+'/schedule')
    assert response.status_code == 200, response.text
    checked = response.json()
    assert checked['can_approve'], checked['conflicts']
    assert checked['person_minutes'] == 11 and checked['elapsed_minutes'] == (1450 if solver == 'reference' else 1448)
    assert [row['label'] for row in checked['steps']] == ['Synthetic preparation','Synthetic cooling','Synthetic freezing','Synthetic thawing']
    freezer = [row for row in checked['storage_allocations'] if row['storage_id'] == spaces['freezer']['id']]
    assert len(freezer) == 1 and D(333) < D(freezer[0]['quantity']) < 400 and freezer[0]['quantity_approximate']
    assert freezer[0]['start'] == '2027-01-04T12:30:00Z' and freezer[0]['end'] == '2027-01-05T12:00:00Z'
    assert a.post(path+'/cooking-release',json={'expected_revision':plan['revision'],'input_digest':checked['input_digest']}).status_code == 200
    # Food history/deadlines are not reset to the later thaw timestamp.
    timing['expected_revision'] = 1 if solver == 'reference' else 2
    timing['handling'][0]['use_by'] = '2027-01-05T12:30:00Z'
    assert a.put(path+'/timing',json=timing).status_code == 200
    checked = a.get(path+'/schedule').json()
    assert not checked['can_approve'] and any(row['code'] == 'EXPIRY' for row in checked['conflicts'])


def test_capacity_confirmation_does_not_invent_freezing_capability(imports_api):
    _, _, _, _, a = imports_api
    root,plan,_,spaces = phases(imports_api)
    freezer = spaces['freezer']
    body = {key:value for key,value in freezer.items() if key not in ('id','revision')}
    body.update(expected_revision=freezer['revision'],capabilities_confirmed=False)
    assert a.put(root+'/kitchen/storage/'+freezer['id'],json=body).status_code == 200
    checked = a.get(root+'/plans/'+plan['id']+'/schedule').json()
    assert not checked['can_approve']
    assert any(row['reason'] == 'STORAGE_CAPABILITY_UNCONFIRMED' for row in checked['conflicts'])
    malformed = {key:value for key,value in body.items() if key != 'expected_revision'}
    malformed.update(name='Synthetic malformed capability',capabilities_confirmed='true')
    assert a.post(root+'/kitchen/storage',json=malformed).status_code == 422
    assert len(a.get(root+'/kitchen').json()['storages']) == 2


def test_reference_reorders_preparation_after_consumption_to_respect_shared_storage(imports_api):
    _, _, _, _, a = imports_api
    from test_cooking_release import other_week
    root,original,_,_,_ = prepare(imports_api)
    source = original['meals'][0]
    created = a.post(root+'/plans',json={'week_start':original['week_start'],'round_id':original['round_id'],'meals':[{
        'local_date':source['local_date'],'slot':source['slot'],'production_key':'storage-order',
        'recipe_version_id':source['recipe_version_id'],'diners':source['diners']}]})
    assert created.status_code == 201
    plan = created.json()
    plan = a.post(root+'/plans/'+plan['id']+'/confirm',json={'expected_revision':plan['revision']}).json()
    food = a.get(root+'/ingredients').json()[0]
    add_stock(a,root,food['id'],'1000')
    space = a.post(root+'/kitchen/storage',json={'name':'Synthetic dry preparation space','capacity':'100','unit':'g','confirmed':True,
        'states':['ambient'],'capabilities_confirmed':True,'capabilities_rule_source':'Synthetic reviewed capacity'}).json()
    production = plan['meals'][0]['production_id']
    timing = {'expected_revision':0,'expected_plan_revision':plan['revision'],'search_limit':100000,
        'productions':[{'production_id':production,'window':{'start':'2027-01-04T12:00:00Z','end':'2027-01-04T13:00:00Z'}}],
        'meals':[{'meal_id':plan['meals'][0]['id'],'at':'2027-01-04T13:00:00Z'}],
        'handling':[{'production_id':production,'prepared_step':'chop','deadline_policy':'not_required','storage_confirmed':True,
            'rule_source':'Synthetic reviewed dry nonperishable preparation','storage_id':space['id'],'storage_quantity':'60','storage_unit':'g','storage_state':'ambient',
            'meal_ready_steps':{plan['meals'][0]['id']:'plate'}}]}
    assert a.put(root+'/plans/'+plan['id']+'/timing',json=timing).status_code == 200
    cook = a.get(root+'/kitchen').json()['cooks'][0]
    cook['windows'][0]['end'] = '2027-01-04T14:00:00Z'
    assert a.put(root+'/kitchen/cooks/'+cook['id'],json={'expected_revision':cook['revision'],
        'membership_id':cook['membership_id'],'name':cook['name'],'windows':cook['windows']}).status_code == 200
    for diner in source['diners']:
        assert a.put(root+'/kitchen/diner-requirements',json={'expected_revision':0,'membership_id':diner['membership_id'],
            'guest_key':diner['guest_key'],'excluded_allergens':[],'reviewed':True}).status_code == 200
    other = other_week(a,root,plan,window_start='2027-01-04T12:00:00Z',window_end='2027-01-04T14:00:00Z')
    external = a.get(root+'/plans/'+other['id']+'/timing').json()
    external['search_limit'] = 100000
    external['handling'][0].update(prepared_step='chop',storage_not_required_confirmed=False,
        storage_id=space['id'],storage_quantity='60',storage_unit='g',storage_state='ambient',
        meal_ready_steps={other['meals'][0]['id']:'plate'})
    assert a.put(root+'/plans/'+other['id']+'/timing',json={**{key:value for key,value in external.items() if key not in ('revision','plan_revision')},
        'expected_revision':external['revision'],'expected_plan_revision':other['revision']}).status_code == 200
    checked = a.get(root+'/plans/'+plan['id']+'/schedule').json()
    assert checked['can_approve'], checked['conflicts']
    external_schedule = a.get(root+'/plans/'+other['id']+'/schedule').json()
    assert not any(row['code'] == 'EQUIPMENT' for row in external_schedule['conflicts'])
    chosen = next(row for row in external_schedule['steps'] if row['label'] == 'Synthetic chop')
    assert chosen['end'] > '2027-01-04T13:00:00Z'

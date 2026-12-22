"""Synthetic reviewed workflow API: scope, revisions, batch and timeline contracts."""
from copy import deepcopy
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.planner.cooking_models import RecipeWorkflow
from test_accounts import client
from test_imports import imports_api
from test_planner_api import setup


def resource(a, root):
    response = a.post(root+'/kitchen/resources', json={'name':'Synthetic combination equipment','capacity':1})
    assert response.status_code == 201, response.text
    return response.json()


def workflow(resource_id):
    return {'expected_revision':0,'batch_servings':'1.5','reviewed':True,'rule_source':'Synthetic reviewed batch',
            'cuisines':['Synthetic cuisine'],'allergens':[],'allergens_reviewed':True,'steps':[
        {'key':'chop','label':'Synthetic chop','kind':'active','duration_minutes':10,'active_cooks':1},
        {'key':'bake','label':'Synthetic bake','kind':'passive','duration_minutes':25,'active_cooks':0,'predecessors':['chop'],'resources':[{'resource_id':resource_id,'units':1}]},
        {'key':'dressing','label':'Synthetic dressing','kind':'active','duration_minutes':5,'active_cooks':1,'predecessors':['chop']},
        {'key':'snack','label':'Synthetic snack','kind':'active','duration_minutes':10,'active_cooks':1,'predecessors':['dressing']},
        {'key':'plate','label':'Synthetic plate','kind':'active','duration_minutes':5,'active_cooks':1,'predecessors':['bake','snack']}]}


def prepare(imports_api):
    _, _, ids, _, a = imports_api
    root, plan, recipes, _, _ = setup(imports_api)
    equipment = resource(a, root)
    response = a.post(root+'/kitchen/cooks', json={'name':'Synthetic cook','membership_id':str(ids['ax']),
            'windows':[{'start':'2027-01-04T12:00:00Z','end':'2027-01-04T13:00:00Z'},
                       {'start':'2027-01-05T12:00:00Z','end':'2027-01-05T13:00:00Z'}]})
    assert response.status_code == 201, response.text
    version = plan['meals'][0]['recipe_version_id']
    response = a.put(root+'/recipe-versions/'+version+'/workflow', json=workflow(equipment['id']))
    assert response.status_code == 200, response.text
    timing = {'expected_revision':0,'expected_plan_revision':plan['revision'],
              'productions':[{'production_id':meal['production_id'],'window':{'start':meal['local_date']+'T12:00:00Z','end':meal['local_date']+'T13:00:00Z'}} for meal in plan['meals']],
              'meals':[{'meal_id':meal['id'],'at':meal['local_date']+'T13:00:00Z'} for meal in plan['meals']]}
    response = a.put(root+'/plans/'+plan['id']+'/timing', json=timing)
    assert response.status_code == 200, response.text
    return root, plan, version, equipment, timing


def test_reviewed_workflow_produces_reference_timeline_and_keeps_release_separate(imports_api):
    _, _, _, _, a = imports_api
    root, plan, version, equipment, timing = prepare(imports_api)
    response = a.get(root+'/plans/'+plan['id']+'/schedule?date=2027-01-04')
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['person_minutes'] == 60 and result['elapsed_minutes'] == 1480
    assert len(result['steps']) == 5
    assert [(row['label'],row['start'][11:16],row['end'][11:16]) for row in result['steps']] == [
        ('Synthetic chop','12:00','12:10'), ('Synthetic dressing','12:10','12:15'),
        ('Synthetic bake','12:10','12:35'), ('Synthetic snack','12:15','12:25'), ('Synthetic plate','12:35','12:40')]
    assert not result['can_approve']
    assert a.get(root+'/plans/'+plan['id']+'/schedule?date=2027-01-04').json() == result
    saved = a.get(root+'/recipe-versions/'+version+'/workflow').json()
    assert saved['batch_servings'] == '1.5' and saved['cuisines'] == ['Synthetic cuisine']
    changed = a.put(root+'/kitchen/resources/'+equipment['id'], json={'expected_revision':1,'name':equipment['name'],'capacity':2})
    assert changed.status_code == 200
    assert a.get(root+'/plans/'+plan['id']+'/schedule').json()['input_digest'] != result['input_digest']


def test_scope_csrf_stale_and_cycle_requests_leave_reviewed_workflow_intact(imports_api):
    _, engine, ids, app, a = imports_api
    root, plan, version, equipment, timing = prepare(imports_api)
    c = client(app, 'c')
    for suffix in ['/kitchen','/recipe-versions/'+version+'/workflow','/plans/'+plan['id']+'/timing','/plans/'+plan['id']+'/schedule']:
        assert c.get(root+suffix).status_code == 404
    bad = workflow(equipment['id'])
    assert c.put(root+'/recipe-versions/'+version+'/workflow', json=bad).status_code == 404
    assert a.put(root+'/recipe-versions/'+version+'/workflow',json=bad,headers={'x-csrf-token':''}).status_code == 403
    assert a.put(root+'/recipe-versions/'+version+'/workflow',json=bad).status_code == 409
    bad['expected_revision'] = 1
    bad['steps'][0]['predecessors'] = ['plate']
    cycle = a.put(root+'/recipe-versions/'+version+'/workflow',json=bad)
    assert cycle.status_code == 422 and cycle.json()['error']['code'] == 'CYCLE'
    foreign = workflow(str(uuid4()))
    foreign['expected_revision'] = 1
    assert a.put(root+'/recipe-versions/'+version+'/workflow',json=foreign).status_code == 404
    assert a.put(root+'/plans/'+plan['id']+'/timing',json=timing).status_code == 409
    foreign_timing = deepcopy(timing)
    foreign_timing['expected_revision'] = 1
    foreign_timing['meals'][0]['meal_id'] = str(uuid4())
    assert a.put(root+'/plans/'+plan['id']+'/timing',json=foreign_timing).status_code == 404
    with Session(engine) as db:
        row = db.scalar(select(RecipeWorkflow))
        assert row.revision == 1 and row.steps[0]['predecessors'] == []


def test_changed_meals_require_timing_review_and_unknown_data_is_not_fabricated(imports_api):
    _, _, _, _, a = imports_api
    root, plan, version, _, _ = prepare(imports_api)
    changed = a.patch(root+'/plans/'+plan['id'], json={'expected_revision':plan['revision'],'locks':{plan['meals'][0]['id']:True}})
    assert changed.status_code == 200
    result = a.get(root+'/plans/'+plan['id']+'/schedule').json()
    assert not result['steps'] and not result['can_approve']
    assert 'TIMING_STALE' in {row['reason'] for row in result['conflicts']}
    before = a.get(root+'/kitchen').json()
    assert len(before['resources']) == 1 and len(before['cooks']) == 1


def test_aware_microsecond_windows_are_conservatively_rounded_inwards(imports_api):
    _, _, _, _, a = imports_api
    root, plan, _, _, timing = prepare(imports_api)
    timing['expected_revision'] = 1
    timing['productions'][0]['window'] = {'start':'2027-01-04T12:00:00.000001Z','end':'2027-01-04T12:40:59.999999Z'}
    assert a.put(root+'/plans/'+plan['id']+'/timing',json=timing).status_code == 200
    result = a.get(root+'/plans/'+plan['id']+'/schedule').json()
    assert not result['steps'] and 'TIME_WINDOW' in {row['code'] for row in result['conflicts']}
    stored = a.get(root+'/plans/'+plan['id']+'/timing').json()
    assert stored['productions'][0]['window']['start'].endswith('00.000001Z')


def test_extra_demand_repeats_reviewed_batches_without_scaling_away_resource_time(imports_api):
    _, _, _, _, a = imports_api
    root, plan, _, _, timing = prepare(imports_api)
    meal = plan['meals'][0]
    updated = a.patch(root+'/plans/'+plan['id'],json={'expected_revision':plan['revision'],'meals':[{
        'id':meal['id'],'local_date':meal['local_date'],'slot':meal['slot'],'production_id':meal['production_id'],
        'recipe_version_id':meal['recipe_version_id'],'diners':[{'guest_key':'synthetic-group','portions':'3'}]}]})
    assert updated.status_code == 200, updated.text
    timing.update(expected_revision=1,expected_plan_revision=updated.json()['revision'])
    assert a.put(root+'/plans/'+plan['id']+'/timing',json=timing).status_code == 200
    result = a.get(root+'/plans/'+plan['id']+'/schedule').json()
    # A bounded reference search may report an incomplete search rather than
    # claim a proof of infeasibility for the interleaved two-batch graph.
    codes = {row['code'] for row in result['conflicts']}
    assert codes & {'TIME_WINDOW', 'SEARCH_LIMIT'}
    assert result['search_complete'] == ('SEARCH_LIMIT' not in codes)
    assert not result['steps'] and not result['can_approve']
    # Widen both the cooking/consumption window and the independent cook calendar.
    # The original recipe and resource capacity stay pinned.
    timing['expected_revision'] = 2
    timing['productions'][0]['window']['end'] = '2027-01-04T14:00:00Z'
    timing['meals'][0]['at'] = '2027-01-04T14:00:00Z'
    cook = a.get(root+'/kitchen').json()['cooks'][0]
    cook['windows'][0]['end'] = '2027-01-04T14:00:00Z'
    assert a.put(root+'/kitchen/cooks/'+cook['id'],json={'expected_revision':cook['revision'],
        'membership_id':cook['membership_id'],'name':cook['name'],'windows':cook['windows']}).status_code == 200
    assert a.put(root+'/plans/'+plan['id']+'/timing',json=timing).status_code == 200
    result = a.get(root+'/plans/'+plan['id']+'/schedule?date=2027-01-04').json()
    assert len(result['steps']) == 10 and result['person_minutes'] == 90
    oven = [row for row in result['steps'] if row['label'] == 'Synthetic bake']
    assert len(oven) == 2 and oven[0]['end'] <= oven[1]['start']


def test_empty_cook_availability_is_not_replaced_by_meal_attendance(imports_api):
    _, _, _, _, a = imports_api
    root, plan, _, _, _ = prepare(imports_api)
    cook = a.get(root+'/kitchen').json()['cooks'][0]
    updated = a.put(root+'/kitchen/cooks/'+cook['id'],json={'expected_revision':cook['revision'],
        'membership_id':cook['membership_id'],'name':cook['name'],'windows':[]})
    assert updated.status_code == 200
    result = a.get(root+'/plans/'+plan['id']+'/schedule').json()
    assert 'TIME_WINDOW' in {row['code'] for row in result['conflicts']}
    assert not result['steps']


def test_optional_cp_sat_timing_uses_same_reviewed_inputs_and_reports_status(imports_api):
    import pytest
    pytest.importorskip('ortools')
    _, _, _, _, a = imports_api
    root, plan, _, _, timing = prepare(imports_api)
    timing.update(expected_revision=1,solver='cp_sat',solver_time_limit_seconds=5)
    assert a.put(root+'/plans/'+plan['id']+'/timing',json=timing).status_code == 200
    result = a.get(root+'/plans/'+plan['id']+'/schedule?date=2027-01-04').json()
    assert len(result['steps']) == 5 and result['person_minutes'] == 60
    assert result['solver_status'] == 'OPTIMAL' and result['solver_time_limit_seconds'] == 5
    assert not result['can_approve']  # Food-safety release remains separate.


def test_missing_optional_solver_returns_actionable_error_and_reference_still_works(imports_api, monkeypatch):
    import builtins
    _, _, _, _, a = imports_api
    root, plan, _, _, timing = prepare(imports_api)
    timing.update(expected_revision=1,solver='cp_sat')
    assert a.put(root+'/plans/'+plan['id']+'/timing',json=timing).status_code == 200
    original_import = builtins.__import__

    def without_solver(name, *args, **kwargs):
        if name.startswith('ortools'):
            raise ImportError('Synthetic missing optional solver')
        return original_import(name, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(builtins, '__import__', without_solver)
        unavailable = a.get(root+'/plans/'+plan['id']+'/schedule')
    assert unavailable.status_code == 422 and unavailable.json()['error']['code'] == 'SOLVER_UNAVAILABLE'
    timing.update(expected_revision=2,solver='reference')
    assert a.put(root+'/plans/'+plan['id']+'/timing',json=timing).status_code == 200
    available = a.get(root+'/plans/'+plan['id']+'/schedule')
    assert available.status_code == 200 and available.json()['solver_status'] == 'FEASIBLE'

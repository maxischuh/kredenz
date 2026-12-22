"""Synthetic independent release, actual stock, provenance and stale-input gates."""
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.modules.inventory.models import Allocation
from app.modules.planner.cooking_models import CookingRelease
from test_imports import imports_api
from test_cooking_api import prepare
from test_shopping_api import add_stock


def ready(imports_api):
    _, _, _, _, a = imports_api
    root, plan, version, resource, timing = prepare(imports_api)
    confirmed = a.post(root+'/plans/'+plan['id']+'/confirm',json={'expected_revision':plan['revision']})
    assert confirmed.status_code == 200, confirmed.text
    plan = confirmed.json()
    timing.update(expected_revision=1,expected_plan_revision=plan['revision'])
    timing['handling'] = [{'production_id':row['production_id'],'deadline_policy':'not_required','storage_confirmed':True,
                          'rule_source':'Synthetic reviewed nonperishable output','prepared_step':'plate',
                          'storage_not_required_confirmed':True} for row in plan['meals']]
    response = a.put(root+'/plans/'+plan['id']+'/timing',json=timing)
    assert response.status_code == 200, response.text
    for diner in plan['meals'][0]['diners']:
        response = a.put(root+'/kitchen/diner-requirements',json={'expected_revision':0,
            'membership_id':diner['membership_id'],'guest_key':diner['guest_key'],'excluded_allergens':[],'reviewed':True})
        assert response.status_code == 200, response.text
    food = a.get(root+'/ingredients').json()[0]
    stock = add_stock(a,root,food['id'],'1000')
    return root, plan, resource, timing, stock


def test_release_reserves_actual_stock_atomically_and_retry_does_not_duplicate(imports_api):
    _, engine, _, _, a = imports_api
    root, plan, resource, timing, stock = ready(imports_api)
    path = root+'/plans/'+plan['id']
    checked = a.get(path+'/schedule').json()
    assert checked['can_approve'], checked['conflicts']
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Allocation)) == 0
    body = {'expected_revision':plan['revision'],'input_digest':checked['input_digest']}
    response = a.post(path+'/cooking-release',json=body)
    assert response.status_code == 200, response.text
    approved = response.json()
    assert approved['current'] and a.get(path+'/cooking-release').json() == approved
    assert a.post(path+'/cooking-release',json=body).json() == approved
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(CookingRelease)) == 1
        allocations = db.scalars(select(Allocation).where(Allocation.active.is_(True))).all()
        assert len(allocations) == 2 and sum(row.quantity for row in allocations) == 600
    assert a.put(root+'/kitchen/resources/'+resource['id'],json={'expected_revision':resource['revision'],'name':resource['name'],'capacity':2}).status_code == 200
    assert not a.get(path+'/cooking-release').json()['current']
    assert a.post(path+'/cooking-release',json=body).json()['error']['code'] == 'COOKING_INPUT_CHANGED'
    current = a.get(path+'/schedule').json()
    response = a.post(path+'/cooking-release',json={**body,'input_digest':current['input_digest']})
    assert response.status_code == 200 and response.json()['id'] != approved['id']
    assert a.get(path+'/cooking-release').json() == response.json()


def test_actual_consumption_deadline_and_unknown_handling_prevent_release(imports_api):
    _, _, _, _, a = imports_api
    root, plan, _, timing, stock = ready(imports_api)
    path = root+'/plans/'+plan['id']
    timing['expected_revision'] = 2
    timing['handling'][0].update(deadline_policy='exclusive',use_by=timing['meals'][0]['at'])
    assert a.put(path+'/timing',json=timing).status_code == 200
    checked = a.get(path+'/schedule').json()
    assert not checked['can_approve'] and 'EXPIRY' in {row['code'] for row in checked['conflicts']}
    refused = a.post(path+'/cooking-release',json={'expected_revision':plan['revision'],'input_digest':checked['input_digest']})
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'COOKING_CONFLICT'
    timing['expected_revision'] = 3
    timing['handling'][0].update(deadline_policy='unknown',use_by=None)
    assert a.put(path+'/timing',json=timing).status_code == 200
    checked = a.get(path+'/schedule').json()
    assert not checked['can_approve'] and 'DEADLINE_UNKNOWN' in {row['reason'] for row in checked['conflicts']}


def test_canonical_allergen_exclusions_block_even_with_feasible_equipment(imports_api):
    _, _, ids, app, a = imports_api
    root, plan, _, _, _ = ready(imports_api)
    path = root+'/plans/'+plan['id']
    allergen = a.post(root+'/kitchen/allergens',json={'name':'Synthetic allergen'})
    assert allergen.status_code == 201
    id = allergen.json()['id']
    version = plan['meals'][0]['recipe_version_id']
    profile = a.get(root+'/recipe-versions/'+version+'/workflow').json()
    body = {key:value for key,value in profile.items() if key not in ('revision','recipe_version_id','needs_review')}
    body['allergens'] = [id]
    assert a.put(root+'/recipe-versions/'+version+'/workflow',json=body).status_code == 200
    requirement = a.get(root+'/kitchen/diner-requirements').json()[0]
    requirement.pop('revision')
    requirement['excluded_allergens'] = [id]
    assert a.put(root+'/kitchen/diner-requirements',json=requirement).status_code == 200
    checked = a.get(path+'/schedule').json()
    assert checked['steps'] and not checked['can_approve']
    assert any(row['code'] == 'NO_MATCH' and row['reason'] == 'ALLERGEN_EXCLUSION' and row['resource_id'] == id for row in checked['conflicts'])
    from test_accounts import client
    c = client(app,'c')
    foreign = c.post(f'/api/v1/households/{ids["y"]}/kitchen/allergens',json={'name':'Other synthetic allergen'}).json()['id']
    body.update(expected_revision=2,allergens=[foreign])
    assert a.put(root+'/recipe-versions/'+version+'/workflow',json=body).status_code == 404
    requirement.update(expected_revision=2,excluded_allergens=[foreign])
    assert a.put(root+'/kitchen/diner-requirements',json=requirement).status_code == 404
    assert a.get(root+'/recipe-versions/'+version+'/workflow').json()['allergens'] == [id]


def test_storage_capacity_units_and_foreign_identities_require_explicit_review(imports_api):
    _, _, ids, app, a = imports_api
    from test_accounts import client
    root, plan, _, timing, _ = ready(imports_api)
    path = root+'/plans/'+plan['id']
    storage = a.post(root+'/kitchen/storage',json={'name':'Synthetic reviewed free capacity','capacity':'100','unit':'g','confirmed':True})
    assert storage.status_code == 201
    storage = storage.json()
    timing['expected_revision'] = 2
    for handling in timing['handling']:
        handling.update(storage_not_required_confirmed=False,storage_id=storage['id'],storage_quantity='101',storage_unit='g')
    assert a.put(path+'/timing',json=timing).status_code == 200
    checked = a.get(path+'/schedule').json()
    assert not checked['can_approve'] and 'STORAGE_CAPACITY' in {row['reason'] for row in checked['conflicts']}
    c = client(app,'c')
    foreign = c.post(f'/api/v1/households/{ids["y"]}/kitchen/storage',json={'name':'Other household capacity','capacity':'1000','unit':'g','confirmed':True}).json()
    timing['expected_revision'] = 3
    timing['handling'][0]['storage_id'] = foreign['id']
    assert a.put(path+'/timing',json=timing).status_code == 404
    assert c.get(path+'/cooking-release').status_code == 404
    assert c.post(path+'/cooking-release',json={'expected_revision':plan['revision'],'input_digest':checked['input_digest']}).status_code == 404


def test_skipped_expired_spare_lot_does_not_invalidate_fully_funded_safe_inputs(imports_api):
    _, _, _, _, a = imports_api
    root, plan, _, _, stock = ready(imports_api)
    add_stock(a,root,stock['ingredient_id'],'100',deadline_policy='exclusive',use_by='2027-01-03T10:00:00Z')
    checked = a.get(root+'/plans/'+plan['id']+'/schedule').json()
    assert checked['can_approve'], checked['conflicts']


def test_changed_recipe_inputs_require_new_workflow_review(imports_api):
    _, _, _, _, a = imports_api
    root, plan, _, _, stock = ready(imports_api)
    meal = plan['meals'][0]
    recipes = a.get(root+'/recipes').json()['items']
    recipe_id = next(card['id'] for card in recipes if card['title'] == meal['title'])
    line = a.get(root+'/recipes/'+recipe_id+'/purchases').json()['lines'][0]
    response = a.put(root+'/recipe-ingredients/'+line['id']+'/purchase',json={'expected_revision':line['revision'],
        'ingredient_id':stock['ingredient_id'],'quantity':'100','unit':'g','confirmed':True})
    assert response.status_code == 200
    checked = a.get(root+'/plans/'+plan['id']+'/schedule').json()
    assert not checked['can_approve'] and 'WORKFLOW_SOURCE_CHANGED' in {row['reason'] for row in checked['conflicts']}


def test_shopping_and_release_share_reviewed_midday_and_exclusive_consumption_windows(imports_api):
    _, _, _, _, a = imports_api
    from test_shopping_api import recalc, all_items
    root, plan, _, _, stock = ready(imports_api)
    path = root+'/plans/'+plan['id']
    body = {'expected_revision':stock['revision'],'ingredient_id':stock['ingredient_id'],'quantity':'1000','unit':'g',
            'available_at':'2027-01-04T12:00:00Z','deadline_policy':'exclusive','use_by':'2027-01-05T13:00:00.000001Z',
            'storage_confirmed':True,'rule_source':'Synthetic exact exclusive deadline'}
    assert a.put(root+'/lots/'+stock['id'],json=body).status_code == 200
    checked = a.get(path+'/schedule').json()
    assert checked['can_approve'], checked['conflicts']
    response = a.post(path+'/cooking-release',json={'expected_revision':plan['revision'],'input_digest':checked['input_digest']})
    assert response.status_code == 200, response.text
    shopping = recalc(a,path)
    assert not shopping['conflicts']
    assert sum(float(item['required_qty']) for item in all_items(shopping)) == 0
    assert a.get(path+'/cooking-release').json()['current']
    stock = a.get(root+'/lots').json()[0]
    body.update(expected_revision=stock['revision'],use_by='2027-01-05T13:00:00Z')
    assert a.put(root+'/lots/'+stock['id'],json=body).status_code == 200
    checked = a.get(path+'/schedule').json()
    assert not checked['can_approve']
    assert any(row['code'] == 'EXPIRY' for row in checked['conflicts'])
    assert not a.get(path+'/cooking-release').json()['current']


def other_week(a, root, plan, *, window_start, window_end, storage=None):
    meal = plan['meals'][0]
    created = a.post(root+'/plans',json={'week_start':'2027-01-11','meals':[{'local_date':'2027-01-11','slot':'lunch',
        'production_key':'synthetic-next-week','recipe_version_id':meal['recipe_version_id'],'diners':meal['diners']}]})
    assert created.status_code == 201
    other = created.json()
    accepted = a.post(root+'/plans/'+other['id']+'/confirm',json={'expected_revision':other['revision']})
    assert accepted.status_code == 200
    other = accepted.json()
    handling = {'production_id':other['meals'][0]['production_id'],'deadline_policy':'not_required',
                'rule_source':'Synthetic reviewed nonperishable fixture','storage_confirmed':True,
                'prepared_step':'plate','storage_not_required_confirmed':storage is None}
    if storage:
        handling.update(storage_id=storage['id'],storage_quantity='60',storage_unit='g')
    response = a.put(root+'/plans/'+other['id']+'/timing',json={'expected_revision':0,'expected_plan_revision':other['revision'],
        'productions':[{'production_id':other['meals'][0]['production_id'],'window':{'start':window_start,'end':window_end}}],
        'meals':[{'meal_id':other['meals'][0]['id'],'at':'2027-01-11T13:00:00Z'}],'handling':[handling]})
    assert response.status_code == 200, response.text
    return other


def test_other_week_production_cannot_double_book_shared_equipment_or_cook(imports_api):
    _, _, _, _, a = imports_api
    root, plan, _, _, _ = ready(imports_api)
    other_week(a,root,plan,window_start='2027-01-04T12:00:00Z',window_end='2027-01-04T13:00:00Z')
    checked = a.get(root+'/plans/'+plan['id']+'/schedule').json()
    assert not checked['can_approve']
    assert {row['code'] for row in checked['conflicts']} & {'TIME_WINDOW','SEARCH_LIMIT'}


def test_storage_is_checked_jointly_through_other_week_actual_consumption(imports_api):
    _, _, _, _, a = imports_api
    root, plan, _, timing, _ = ready(imports_api)
    storage = a.post(root+'/kitchen/storage',json={'name':'Synthetic shared free capacity','capacity':'100','unit':'g','confirmed':True}).json()
    timing['expected_revision'] = 2
    for handling in timing['handling']:
        handling.update(storage_not_required_confirmed=False,storage_id=storage['id'],storage_quantity='60',storage_unit='g')
    assert a.put(root+'/plans/'+plan['id']+'/timing',json=timing).status_code == 200
    cook = a.get(root+'/kitchen').json()['cooks'][0]
    cook['windows'][0]['start'] = '2027-01-04T11:00:00Z'
    assert a.put(root+'/kitchen/cooks/'+cook['id'],json={'expected_revision':cook['revision'],
        'membership_id':cook['membership_id'],'name':cook['name'],'windows':cook['windows']}).status_code == 200
    other_week(a,root,plan,window_start='2027-01-04T11:00:00Z',window_end='2027-01-04T12:00:00Z',storage=storage)
    checked = a.get(root+'/plans/'+plan['id']+'/schedule').json()
    assert not checked['can_approve']
    assert any(row['code'] == 'EQUIPMENT' and row['reason'] == 'STORAGE_CAPACITY' for row in checked['conflicts'])
    assert checked['steps'] == []  # No unsafe partial schedule survives joint storage validation.


def test_upgrade_preserves_legacy_allergen_labels_as_unreviewed_canonical_ids(imports_api):
    import json
    import os
    from pathlib import Path
    import subprocess
    import sys
    from sqlalchemy import text
    from conftest import migrate
    from app.modules.planner.cooking_models import RecipeWorkflow
    settings, engine, _, _, a = imports_api
    from test_cooking_api import prepare
    root, plan, version, _, _ = prepare(imports_api)
    environment = {'PATH':os.defpath,'POSTGRES_HOST':settings.host,'POSTGRES_PORT':str(settings.port),
                   'POSTGRES_USER':settings.user,'POSTGRES_DB':settings.db,'POSTGRES_PASSWORD':'synthetic'}
    subprocess.run([sys.executable,'-m','alembic','downgrade','0012'],cwd=Path(__file__).resolve().parents[1],
                   env=environment,check=True,capture_output=True)
    with engine.begin() as connection:
        connection.execute(text('UPDATE recipe_workflows SET allergens=CAST(:labels AS jsonb) WHERE recipe_version_id=:version'),
                           {'labels':json.dumps(['Legacy_peanut']),'version':version})
    migrate(settings)
    profile = a.get(root+'/recipe-versions/'+version+'/workflow')
    assert profile.status_code == 200, profile.text
    profile = profile.json()
    canonical = a.get(root+'/kitchen').json()['allergens']
    assert len(canonical) == 1 and canonical[0]['name'] == 'Legacy_peanut'
    assert profile['allergens'] == [canonical[0]['id']]
    assert profile['needs_review'] and not profile['allergens_reviewed'] and not profile['reviewed']


def test_day_timeline_treats_midnight_end_as_exclusive_without_changing_totals(imports_api):
    _, _, _, _, a = imports_api
    root, plan, _, timing, _ = ready(imports_api)
    version = plan['meals'][0]['recipe_version_id']
    profile = a.get(root+'/recipe-versions/'+version+'/workflow').json()
    body = {key:value for key,value in profile.items() if key not in ('revision','recipe_version_id','needs_review')}
    body['steps'] = [{'key':'overnight','label':'Synthetic passive work','kind':'passive','duration_minutes':60,'active_cooks':0}]
    assert a.put(root+'/recipe-versions/'+version+'/workflow',json=body).status_code == 200
    timing['expected_revision'] = 2
    # Household dates use Europe/Berlin; midnight there is 23:00 UTC in January.
    timing['productions'][1]['window'] = {'start':'2027-01-04T22:00:00Z','end':'2027-01-04T23:00:00Z'}
    for policy in timing['handling']:
        policy['prepared_step'] = 'overnight'
    assert a.put(root+'/plans/'+plan['id']+'/timing',json=timing).status_code == 200
    monday = a.get(root+'/plans/'+plan['id']+'/schedule?date=2027-01-04').json()
    tuesday = a.get(root+'/plans/'+plan['id']+'/schedule?date=2027-01-05').json()
    assert len(monday['steps']) == 2 and tuesday['steps'] == []
    assert monday['elapsed_minutes'] == tuesday['elapsed_minutes'] == 660
    assert monday['person_minutes'] == tuesday['person_minutes'] == 0

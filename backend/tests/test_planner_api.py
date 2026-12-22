"""Synthetic candidates, privacy, revision and inventory preview tests."""
import json
from uuid import UUID, uuid4
from decimal import Decimal as D
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.modules.inventory.models import Allocation
from app.modules.planner.models import PlanVariant
from app.modules.plans.models import Plan, Production
from app.modules.shopping.models import ShoppingItem
from test_accounts import client
from test_imports import imports_api, upload
from test_import_parser import FIXTURE
from test_inventory import ingredient
from test_shopping_api import map_lines, all_items


def setup(imports_api, *, complete=True, locked=False):
    _, engine, ids, app, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    recipes = []
    for index in range(2):
        raw = json.loads(FIXTURE.read_bytes())
        raw.update(id='variant-'+str(index), title='Synthetic alternative '+str(index), ingredients='100 g synthetic input')
        raw['yield'] = '1 Portion'
        assert upload(a, ids['x'], json.dumps(raw)).status_code == 201
    cards = a.get(root+'/recipes').json()['items']
    food = ingredient(a, root)
    for card in cards:
        purchase = a.get(root+'/recipes/'+card['id']+'/purchases').json()
        map_lines(a, root, purchase, food['id'], ['100' if card['title'].endswith('0') else '200'])
        recipes.append({'id': card['id'], 'version': purchase['recipe_version_id']})
    round_response = a.post(root+'/rounds', json={'week_start':'2027-01-04','membership_ids':[str(ids['ax']),str(ids['bx'])], 'recipe_ids':[recipe['id'] for recipe in recipes]})
    assert round_response.status_code == 201, round_response.text
    round_id = round_response.json()['id']
    b = client(app, 'b')
    for index, recipe in enumerate(recipes):
        assert a.put(root+'/rounds/'+round_id+'/votes/'+recipe['id'], json={'choice':'favorite' if index == 0 else 'yes'}).status_code == 200
        if complete:
            assert b.put(root+'/rounds/'+round_id+'/votes/'+recipe['id'], json={'choice':'yes'}).status_code == 200
    meals = [{'local_date': day,'slot':'dinner','production_key':'batch-'+str(index),'recipe_version_id':recipes[1]['version'],
              'locked':locked and index == 0,'diners':[{'membership_id':str(ids['ax']),'portions':'1'},{'guest_key':'synthetic-guest','portions':'0.5'}]} for index,day in enumerate(['2027-01-04','2027-01-05'])]
    created = a.post(root+'/plans', json={'week_start':'2027-01-04','round_id':round_id,'meals':meals})
    assert created.status_code == 201, created.text
    return root, created.json(), recipes, round_id, b


def variants(a, root, plan, **kwargs):
    response = a.post(root+'/plans/'+plan['id']+'/variants', json={'expected_revision':plan['revision'],'modes':['balanced','quick','diverse'],**kwargs})
    assert response.status_code == 200, response.text
    return response.json()


def test_four_assignments_three_distinct_unchecked_previews_and_no_inventory_writes(imports_api):
    _, engine, _, _, a = imports_api
    root, plan, recipes, _, _ = setup(imports_api)
    before = a.get(root+'/plans/'+plan['id']).json()
    result = variants(a, root, plan)
    assert result['search_complete'] and result['assignments_count'] == 4
    assert len(result['alternatives']) == 3
    assert [row['mode'] for row in result['alternatives']] == ['balanced','quick','diverse']
    assert result['alternatives'][0]['score'] == '100'  # The other voter is not a diner.
    assert all(meal['production_id'] is None and meal['production_key'] and meal['source_production_id'] for meal in result['alternatives'][0]['meals'])
    identities = [tuple(meal['recipe_version_id'] for meal in variant['meals']) for variant in result['alternatives']]
    assert len(set(identities)) == 3 and identities[0] == (recipes[0]['version'],)*2
    for variant in result['alternatives']:
        assert variant['validation_status'] == 'unchecked' and variant['can_approve'] is False
        assert variant['included_metrics'] == ['preference']
        assert 'time' in variant['omitted_metrics']
        assert {conflict['code'] for conflict in variant['conflicts']} >= {'SCHEDULE_UNCHECKED','ALLERGENS_UNREVIEWED'}
        assert variant['purchase_deltas'] is not None
    assert a.get(root+'/plans/'+plan['id']).json() == before
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(PlanVariant)) == 3
        assert db.scalar(select(func.count()).select_from(Production)) == 2
        assert db.scalar(select(func.count()).select_from(Allocation)) == 0
        assert db.scalar(select(func.count()).select_from(ShoppingItem)) == 0
    assert variants(a, root, plan) == result
    assert a.post(root+'/plans/'+plan['id']+'/variants', headers={'accept-language':'en'},json={'expected_revision':plan['revision'],'modes':['balanced','quick','diverse']}).json() == result


def test_lock_pins_production_and_veto_makes_the_lock_impossible(imports_api):
    _, _, _, _, a = imports_api
    root, plan, recipes, round_id, _ = setup(imports_api, locked=True)
    locked = variants(a, root, plan)
    assert locked['assignments_count'] == 2
    assert all(variant['meals'][0]['recipe_version_id'] == recipes[1]['version'] for variant in locked['alternatives'])
    assert a.put(root+'/rounds/'+round_id+'/votes/'+recipes[1]['id'],json={'choice':'no'}).status_code == 200
    impossible = variants(a, root, plan)
    assert not impossible['alternatives']
    assert 'LOCK_CONFLICT' in {conflict['code'] for conflict in impossible['conflicts']}


def test_incomplete_round_hides_counts_scores_and_a_private_veto(imports_api):
    _, _, _, _, a = imports_api
    root, plan, recipes, round_id, b = setup(imports_api, complete=False, locked=True)
    before = variants(b, root, plan)
    assert before['alternatives'] == [] and before['assignments_count'] == 0
    assert [item['code'] for item in before['conflicts']] == ['ROUND_INCOMPLETE']
    assert a.put(root+'/rounds/'+round_id+'/votes/'+recipes[1]['id'],json={'choice':'no'}).status_code == 200
    after = variants(b, root, plan)
    for key in ['alternatives','assignments_count','visited_nodes','search_complete','conflicts']:
        assert after[key] == before[key]
    assert 'rejected' not in json.dumps(after) and 'favorite' not in json.dumps(after)


def test_apply_is_an_explicit_draft_change_and_retry_does_not_duplicate_it(imports_api):
    _, engine, _, _, a = imports_api
    root, plan, recipes, _, _ = setup(imports_api)
    confirmed = a.post(root+'/plans/'+plan['id']+'/confirm',json={'expected_revision':plan['revision']})
    assert confirmed.status_code == 200, confirmed.text
    plan = confirmed.json()
    preview = variants(a, root, plan)['alternatives'][0]
    path = root+'/plans/'+plan['id']+'/variants/'+preview['id']+'/apply'
    applied = a.post(path,json={'expected_revision':plan['revision']})
    assert applied.status_code == 200, applied.text
    draft = applied.json()
    assert draft['state'] == 'draft' and draft['id'] != plan['id'] and draft['based_on_plan_id'] == plan['id']
    assert all(meal['recipe_version_id'] == recipes[0]['version'] for meal in draft['meals'])
    assert a.get(root+'/plans/'+plan['id']).json() == plan
    assert a.post(path,json={'expected_revision':plan['revision']}).json() == draft
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Plan)) == 2
        assert db.scalar(select(func.count()).select_from(Allocation)) == 0


def test_changed_votes_purchase_inputs_and_plan_revisions_invalidate_unapplied_previews(imports_api):
    _, _, _, _, a = imports_api
    root, plan, recipes, round_id, _ = setup(imports_api)
    preview = variants(a, root, plan)['alternatives'][0]
    path = root+'/plans/'+plan['id']+'/variants/'+preview['id']+'/apply'
    assert a.put(root+'/rounds/'+round_id+'/votes/'+recipes[0]['id'],json={'choice':'yes'}).status_code == 200
    stale = a.post(path,json={'expected_revision':plan['revision']})
    assert stale.status_code == 409 and stale.json()['error']['code'] == 'VARIANT_INPUT_CHANGED'
    next_preview = variants(a, root, plan)['alternatives'][0]
    lock = a.patch(root+'/plans/'+plan['id'],json={'expected_revision':plan['revision'],'locks':{plan['meals'][0]['id']:True}})
    assert lock.status_code == 200
    assert a.post(root+'/plans/'+plan['id']+'/variants/'+next_preview['id']+'/apply',json={'expected_revision':plan['revision']}).status_code == 409


def test_variant_search_limit_and_household_authentication(imports_api):
    _, _, _, app, a = imports_api
    root, plan, _, _, _ = setup(imports_api)
    limited = variants(a, root, plan,node_limit=1)
    assert not limited['search_complete'] and 'SEARCH_LIMIT' in {item['code'] for item in limited['conflicts']}
    result = variants(a, root, plan)
    c = client(app,'c')
    body = {'expected_revision':plan['revision'],'modes':['balanced']}
    assert c.post(root+'/plans/'+plan['id']+'/variants',json=body).status_code == 404
    assert c.post(root+'/plans/'+plan['id']+'/variants/'+result['alternatives'][0]['id']+'/apply',json={'expected_revision':plan['revision']}).status_code == 404
    assert a.post(root+'/plans/'+plan['id']+'/variants',headers={'x-csrf-token':''},json=body).status_code == 403
    assert a.post(root+'/plans/'+plan['id']+'/variants',json={**body,'weights':{key:0 for key in ['preference','nutrition','time','reuse','variety','waste']}}).status_code == 422


def test_purchase_mapping_change_invalidates_preview_without_mutating_the_plan(imports_api):
    _, _, _, _, a = imports_api
    root, plan, recipes, _, _ = setup(imports_api)
    preview = variants(a, root, plan)['alternatives'][0]
    purchase = a.get(root+'/recipes/'+recipes[0]['id']+'/purchases').json()
    line = purchase['lines'][0]
    assert a.put(root+'/recipe-ingredients/'+line['id']+'/purchase',json={
        'expected_revision':line['revision'],'ingredient_id':line['ingredient_id'],'quantity':'300','unit':'g','confirmed':True}).status_code == 200
    result = a.post(root+'/plans/'+plan['id']+'/variants/'+preview['id']+'/apply',json={'expected_revision':plan['revision']})
    assert result.status_code == 409 and result.json()['error']['code'] == 'VARIANT_INPUT_CHANGED'
    assert a.get(root+'/plans/'+plan['id']).json() == plan


def test_external_carry_in_production_cannot_be_swapped_by_current_week_search(imports_api):
    _, _, ids, _, a = imports_api
    root, plan, recipes, _, _ = setup(imports_api)
    prior = a.post(root+'/plans',json={'week_start':'2026-12-28','meals':[
        {'local_date':'2027-01-03','slot':'dinner','production_key':'prior','recipe_version_id':recipes[1]['version'],
         'diners':[{'membership_id':str(ids['ax']),'portions':'1'}]}]}).json()
    assert a.post(root+'/plans/'+prior['id']+'/confirm',json={'expected_revision':prior['revision']}).status_code == 200
    production_id = prior['productions'][0]['production_id']
    original = plan['meals'][0]
    changed = a.patch(root+'/plans/'+plan['id'],json={'expected_revision':plan['revision'],'meals':[
        {'id':original['id'],'local_date':original['local_date'],'slot':original['slot'],'production_id':production_id,
         'recipe_version_id':recipes[1]['version'],'diners':original['diners']}]} )
    assert changed.status_code == 200, changed.text
    plan = changed.json()
    result = variants(a, root, plan)
    assert result['assignments_count'] == 2
    assert all(variant['meals'][0]['recipe_version_id'] == recipes[1]['version'] for variant in result['alternatives'])
    preview = result['alternatives'][0]
    applied = a.post(root+'/plans/'+plan['id']+'/variants/'+preview['id']+'/apply',json={'expected_revision':plan['revision']})
    assert applied.status_code == 200, applied.text
    assert applied.json()['meals'][0]['production_id'] == production_id
    assert a.get(root+'/plans/'+prior['id']).json()['state'] == 'confirmed'


def test_fixed_reservations_are_retained_in_unchecked_proposals(imports_api):
    from test_shopping_api import add_stock, recalc
    from app.modules.inventory.models import Lot
    _, engine, _, _, a = imports_api
    root, plan, recipes, _, _ = setup(imports_api)
    purchase = a.get(root+'/recipes/'+recipes[0]['id']+'/purchases').json()
    stock = add_stock(a,root,purchase['lines'][0]['ingredient_id'],amount='150')
    plan = a.post(root+'/plans/'+plan['id']+'/confirm',json={'expected_revision':plan['revision']}).json()
    recalc(a,root+'/plans/'+plan['id'])
    latest = a.get(root+'/lots').json()[0]
    reserved = a.post(root+'/lots/'+stock['id']+'/reservations',json={'expected_revision':latest['revision'],
        'production_id':plan['productions'][0]['production_id'],'quantity':'50'})
    assert reserved.status_code == 200, reserved.text
    recalc(a,root+'/plans/'+plan['id'])
    def state():
        with Session(engine) as db:
            return (db.get(Lot,UUID(stock['id'])).quantity,
                    sorted((str(row.id),str(row.lot_id),str(row.production_id),row.quantity,row.active,row.manual,row.revision) for row in db.scalars(select(Allocation))))
    before = state()
    result = variants(a,root,plan)
    assert result['alternatives']
    reserved_production = plan['productions'][0]['production_id']
    retained,changed = [],[]
    for item in result['alternatives']:
        choice = next(meal for meal in item['meals'] if meal['source_production_id'] == reserved_production)
        (retained if choice['production_id'] == reserved_production else changed).append(item)
    assert retained and changed
    assert all('RESERVATION_DEMAND_CHANGED' not in {conflict['code'] for conflict in item['conflicts']} and item['purchase_deltas'] is not None for item in retained)
    assert all('RESERVATION_DEMAND_CHANGED' in {conflict['code'] for conflict in item['conflicts']} and item['purchase_deltas'] is None for item in changed)
    assert state() == before



def test_manual_meals_remain_explicit_unknown_productions_in_previews(imports_api):
    _, _, _, _, a = imports_api
    root, plan, _, _, _ = setup(imports_api)
    changed = a.patch(root+'/plans/'+plan['id'],json={'expected_revision':plan['revision'],'meals':[
        {'local_date':'2027-01-06','slot':'breakfast','production_key':'manual','manual_title':'Original manual breakfast',
         'diners':[{'guest_key':'another-accountless-guest','portions':'2'}]}]})
    assert changed.status_code == 200, changed.text
    result = variants(a,root,changed.json())
    assert result['assignments_count'] == 4
    for preview in result['alternatives']:
        manual = preview['meals'][-1]
        assert manual['recipe_version_id'] is None and manual['title'] == 'Original manual breakfast'
        assert manual['production_id'] == manual['source_production_id'] and manual['production_key'] is None
        assert preview['score'] is None and preview['metrics']['preference'] is None
        assert preview['purchase_deltas'] is None
        assert 'SHOPPING_MANUAL_MEAL' in {conflict['code'] for conflict in preview['conflicts']}

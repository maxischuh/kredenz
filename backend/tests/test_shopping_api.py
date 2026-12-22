from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D
import json
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.inventory.models import Allocation
from app.modules.shopping.models import ShoppingItem
from test_accounts import client
from test_import_parser import FIXTURE
from test_imports import imports_api, upload
from test_inventory import component, ingredient


def prepare(imports_api, ingredients='300 g pepper\n200 g pepper\n250 g pepper'):
    _, _, ids, _, a = imports_api
    raw = json.loads(FIXTURE.read_bytes())
    raw.update(ingredients=ingredients, title='Synthetic shopping meal')
    raw['yield'] = '1 Portion'
    assert upload(a, ids['x'], json.dumps(raw)).status_code == 201
    root = f'/api/v1/households/{ids["x"]}'
    recipe = a.get(root+'/recipes').json()['items'][0]
    purchases = a.get(root+f'/recipes/{recipe["id"]}/purchases').json()
    return root, recipe, purchases


def map_lines(a, root, purchases, iid, amounts, units=None):
    for index, (line, amount) in enumerate(zip(purchases['lines'], amounts, strict=True)):
        response = a.put(root+f'/recipe-ingredients/{line["id"]}/purchase', json={
            'expected_revision': line['revision'], 'ingredient_id': iid, 'quantity': amount,
            'unit': units[index] if units else 'g', 'confirmed': True})
        assert response.status_code == 200, response.text


def plan_for(a, root, purchases, meals=None, week='2027-01-04'):
    if meals is None:
        meals = [{'local_date': week, 'slot': 'dinner', 'production_key': 'batch',
                  'recipe_version_id': purchases['recipe_version_id'], 'diners': [{'guest_key': 'solo', 'portions': '1'}]}]
    draft = a.post(root+'/plans', json={'week_start': week, 'meals': meals})
    assert draft.status_code == 201, draft.text
    path = root+'/plans/'+draft.json()['id']
    confirmed = a.post(path+'/confirm', json={'expected_revision': draft.json()['revision']})
    assert confirmed.status_code == 200, confirmed.text
    return path, confirmed.json()


def recalc(a, path, *, store=None):
    current = a.get(path+'/shopping')
    assert current.status_code == 200, current.text
    state = current.json()
    response = a.post(path+'/shopping/recalculate', json={'expected_revision': state['plan_revision'],
                      'expected_list_revision': state['revision'], 'store_id': store})
    assert response.status_code == 200, response.text
    return response.json()


def all_items(view):
    return [item for section in view['sections'] for item in section['items']]


def add_stock(a, root, iid, amount='150', **fields):
    body = {'ingredient_id': iid, 'quantity': amount, 'unit': 'g', 'available_at': '2027-01-03T00:00:00+01:00',
            'storage_confirmed': True, 'deadline_policy': 'not_required', 'rule_source': 'Synthetic explicit storage confirmation', **fields}
    response = a.post(root+'/lots', json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_pepper_contract_store_packages_and_readonly_get(imports_api):
    _, engine, _, _, a = imports_api
    root, _, purchases = prepare(imports_api)
    pepper = ingredient(a, root, 'Synthetic peppers')
    map_lines(a, root, purchases, pepper['id'], ['300', '200', '250'])
    stock = add_stock(a, root, pepper['id'])
    store = a.post(root+'/stores', json={'name': 'My original store name'}).json()
    path = root+f'/stores/{store["id"]}/products/{pepper["id"]}'
    section = next(section for section in store['sections'] if section['code'] == 'produce')
    location = a.put(path, json={'expected_revision': 0, 'section_id': section['id'], 'package_qty': '500', 'package_unit': 'g'})
    assert location.status_code == 200, location.text
    plan_path, plan = plan_for(a, root, purchases)
    before = a.get(plan_path+'/shopping').json()
    assert before['stale'] and before['list_id'] is None
    assert before['sections'][-1]['code'] == 'frozen'
    result = recalc(a, plan_path, store=store['id'])
    assert not result['stale'] and not result['conflicts']
    items = all_items(result)
    assert len(items) == 1
    row = items[0]
    assert row['gross_qty'] == '750' and row['stock_qty'] == '150'
    assert row['required_qty'] == '600' and row['outstanding_qty'] == '600'
    assert row['purchase_qty'] == '1000' and row['leftover_qty'] == '400' and row['packages'] == 2
    assert row['recipe_ids'] == [purchases['recipe_id']]
    repeated = recalc(a, plan_path, store=store['id'])
    assert repeated == result
    assert a.get(plan_path+'/shopping').json() == result
    with Session(engine) as db:
        allocations = db.scalars(select(Allocation).where(Allocation.active.is_(True))).all()
        assert sum(row.quantity for row in allocations) == 150
        assert {str(row.lot_id) for row in allocations} == {stock['id']}


def test_sauce_residual_is_expanded_after_prepared_stock_once(imports_api):
    _, engine, _, _, a = imports_api
    root, _, purchases = prepare(imports_api, 'Explicit sauce component')
    tomato = ingredient(a, root)
    sauce = component(a, root, tomato['id'])
    line = purchases['lines'][0]
    response = a.put(root+f'/recipe-ingredients/{line["id"]}/purchase', json={
        'expected_revision': line['revision'], 'component_version_id': sauce['id'], 'quantity': '1000', 'unit': 'g', 'confirmed': True})
    assert response.status_code == 200, response.text
    meals = [{'local_date': '2027-01-04', 'slot': 'dinner', 'production_key': 'mon', 'recipe_version_id': purchases['recipe_version_id'],
              'diners': [{'guest_key': 'guest', 'portions': '0.6'}]},
             {'local_date': '2027-01-05', 'slot': 'lunch', 'production_key': 'tue', 'recipe_version_id': purchases['recipe_version_id'],
              'diners': [{'guest_key': 'guest', 'portions': '0.4'}]}]
    path, _ = plan_for(a, root, purchases, meals)
    full = recalc(a, path)
    assert all_items(full)[0]['required_qty'] == '1200'
    assert len(full['components']) == 1 and full['components'][0]['residual_qty'] == '1000'
    stock = a.post(root+'/lots', json={'component_version_id': sauce['id'], 'quantity': '200', 'unit': 'g',
                   'available_at': '2027-01-05T00:00:00+01:00', 'prepared_at': '2027-01-04T20:00:00+01:00',
                   'cooled_at': '2027-01-04T20:10:00+01:00', 'storage_confirmed': True,
                   'deadline_policy': 'exclusive', 'use_by': '2027-01-06T00:00:00+01:00', 'rule_source': 'Synthetic confirmed deadline'})
    assert stock.status_code == 201, stock.text
    reduced = recalc(a, path)
    assert all_items(reduced)[0]['required_qty'] == '960'
    assert reduced['components'][0]['stock_qty'] == '200' and reduced['components'][0]['residual_qty'] == '800'
    assert any(conflict['code'] == 'LOT_NOT_READY' for conflict in reduced['conflicts'])
    with Session(engine) as db:
        assert sum(row.quantity for row in db.scalars(select(Allocation).where(Allocation.active.is_(True)))) == 200


def test_fixed_tuesday_component_reservation_is_not_reassigned_and_invalid_storage_requires_review(imports_api):
    from app.modules.inventory.schemas import LotBody
    _, _, _, _, a = imports_api
    root, _, purchases = prepare(imports_api, 'Explicit sauce component')
    sauce = component(a, root, ingredient(a, root)['id'])
    line = purchases['lines'][0]
    assert a.put(root+f'/recipe-ingredients/{line["id"]}/purchase', json={'expected_revision': line['revision'],
        'component_version_id': sauce['id'], 'quantity': '1000', 'unit': 'g', 'confirmed': True}).status_code == 200
    meals = [{'local_date': '2027-01-04', 'slot': 'dinner', 'production_key': 'mon', 'recipe_version_id': purchases['recipe_version_id'],
              'diners': [{'guest_key': 'solo', 'portions': '0.6'}]},
             {'local_date': '2027-01-05', 'slot': 'lunch', 'production_key': 'tue', 'recipe_version_id': purchases['recipe_version_id'],
              'diners': [{'guest_key': 'solo', 'portions': '0.4'}]}]
    path, plan = plan_for(a, root, purchases, meals)
    stock = a.post(root+'/lots', json={'component_version_id': sauce['id'], 'quantity': '200', 'unit': 'g',
        'available_at': '2027-01-03T00:00:00+01:00', 'storage_confirmed': True,
        'deadline_policy': 'exclusive', 'use_by': '2027-01-06T00:00:00+01:00', 'rule_source': 'Synthetic explicit deadline'}).json()
    tuesday = next(meal['production_id'] for meal in plan['meals'] if meal['local_date'] == '2027-01-05')
    response = a.post(root+f'/lots/{stock["id"]}/reservations', json={'expected_revision': stock['revision'], 'production_id': tuesday, 'quantity': '200'})
    assert response.status_code == 200, response.text
    reserved = response.json()
    assert len(reserved['reservations']) == 1
    reservation = reserved['reservations'][0]
    assert reservation['manual'] and reservation['production_id'] == tuesday
    result = recalc(a, path)
    assert all_items(result)[0]['required_qty'] == '960'
    assert result['components'][0]['residual_qty'] == '800'
    assert recalc(a, path) == result
    body = {key: reserved[key] for key in LotBody.model_fields}
    refused = a.put(root+f'/lots/{stock["id"]}', json={**body, 'expected_revision': reserved['revision'], 'quantity': '100'})
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'LOT_RESERVED'
    body.update(expected_revision=reserved['revision'], status='quarantined')
    assert a.put(root+f'/lots/{stock["id"]}', json=body).status_code == 200
    current = a.get(path+'/shopping').json()
    failed = a.post(path+'/shopping/recalculate', json={'expected_revision': current['plan_revision'], 'expected_list_revision': current['revision']})
    assert failed.status_code == 409 and failed.json()['error']['code'] == 'RESERVATION_INVALID'
    assert a.delete(root+f'/lots/{stock["id"]}/reservations/{reservation["id"]}?expected_revision={reservation["revision"]}').status_code == 204
    released = recalc(a, path)
    assert all_items(released)[0]['required_qty'] == '1200'
    assert any(conflict['code'] == 'LOT_UNAVAILABLE' for conflict in released['conflicts'])


def test_units_states_and_default_frozen_order_are_not_changed_by_account_language(imports_api):
    _, _, _, _, a = imports_api
    root, _, purchases = prepare(imports_api, '1 litre\n250 ml\n2 pieces')
    liquid = ingredient(a, root, 'Original nontranslated name', category='frozen', default_unit='ml')
    map_lines(a, root, purchases, liquid['id'], ['1', '250', '2'], ['l', 'ml', 'piece'])
    path, _ = plan_for(a, root, purchases)
    first = recalc(a, path)
    assert {(row['required_qty'], row['unit']) for row in all_items(first)} == {('1250', 'ml'), ('2', 'piece')}
    assert len(first['sections'][-1]['items']) == 2
    assert first['sections'][-1]['code'] == 'frozen'
    assert a.patch('/api/v1/me', json={'ui_language': 'en'}).status_code == 200
    assert a.get(path+'/shopping').json() == first
    assert a.patch('/api/v1/me', json={'ui_language': 'de'}).status_code == 200
    assert a.get(path+'/shopping').json() == first


def test_invalid_lot_is_not_deducted_and_changed_stock_marks_cached_list_stale(imports_api):
    _, _, _, _, a = imports_api
    root, _, purchases = prepare(imports_api, '300 g pepper')
    pepper = ingredient(a, root, 'Synthetic peppers')
    map_lines(a, root, purchases, pepper['id'], ['300'])
    stock = add_stock(a, root, pepper['id'], deadline_policy='unknown')
    path, _ = plan_for(a, root, purchases)
    result = recalc(a, path)
    assert all_items(result)[0]['required_qty'] == '300'
    assert result['conflicts'][0]['code'] == 'LOT_DEADLINE_UNKNOWN'
    body = {key: stock[key] for key in ('ingredient_id', 'quantity', 'unit', 'available_at', 'storage_confirmed', 'rule_source')}
    body.update(expected_revision=stock['revision'], deadline_policy='exclusive', use_by='2027-01-05T00:00:00+01:00')
    assert a.put(root+f'/lots/{stock["id"]}', json=body).status_code == 200
    assert a.get(path+'/shopping').json()['stale']
    updated = recalc(a, path)
    assert all_items(updated)[0]['required_qty'] == '150'
    assert not updated['conflicts']


def test_legacy_invalid_purchase_unit_is_unresolved_instead_of_a_server_error(imports_api):
    from app.modules.nutrition.models import RecipeIngredient
    _, engine, _, _, a = imports_api
    root, _, purchases = prepare(imports_api, '300 g pepper')
    pepper = ingredient(a, root, 'Synthetic peppers')
    map_lines(a, root, purchases, pepper['id'], ['300'])
    with Session(engine) as db, db.begin():
        line = db.get(RecipeIngredient, UUID(purchases['lines'][0]['id']))
        line.purchase_unit = ' '
        line.revision += 1
    path, _ = plan_for(a, root, purchases)
    result = recalc(a, path)
    assert not all_items(result)
    assert result['conflicts'][0]['code'] == 'SHOPPING_INPUT_UNRESOLVED'


def test_unresolved_pinned_old_source_requires_a_new_plan_instead_of_an_uneditable_form(imports_api):
    _, _, ids, _, a = imports_api
    root, _, purchases = prepare(imports_api, '300 g pepper')
    path, _ = plan_for(a, root, purchases)
    raw = json.loads(FIXTURE.read_bytes())
    raw.update(ingredients='300 g pepper', title='New source title')
    raw['yield'] = '1 Portion'
    assert upload(a, ids['x'], json.dumps(raw)).json()['updated'] == 1
    result = recalc(a, path)
    assert result['conflicts'][0]['code'] == 'SHOPPING_SOURCE_VERSION_CHANGED'
    assert result['conflicts'][0]['params']['recipe_id'] == purchases['recipe_id']


def test_physical_recount_releases_generated_reservations_before_recalculating(imports_api):
    from app.modules.inventory.schemas import LotBody
    _, _, _, _, a = imports_api
    root, _, purchases = prepare(imports_api, '300 g pepper')
    pepper = ingredient(a, root, 'Synthetic peppers')
    map_lines(a, root, purchases, pepper['id'], ['300'])
    stock = add_stock(a, root, pepper['id'])
    path, _ = plan_for(a, root, purchases)
    assert all_items(recalc(a, path))[0]['required_qty'] == '150'
    current = a.get(root+'/lots').json()[0]
    assert current['reserved_qty'] == '150'
    body = {key: current[key] for key in LotBody.model_fields}
    changed = a.put(root+f'/lots/{stock["id"]}', json={**body, 'expected_revision': current['revision'], 'quantity': '100'})
    assert changed.status_code == 200 and changed.json()['reserved_qty'] == '0'
    assert all_items(recalc(a, path))[0]['required_qty'] == '200'
    wrong_unit = a.put(root+f'/lots/{stock["id"]}', json={**body, 'expected_revision': changed.json()['revision'], 'unit': 'kg'})
    assert wrong_unit.status_code == 409 and wrong_unit.json()['error']['code'] == 'LOT_IDENTITY_IMMUTABLE'


def test_manual_items_and_purchases_survive_recalculation_and_reopen_only_unmet_increase(imports_api):
    _, engine, _, _, a = imports_api
    root, _, purchases = prepare(imports_api, '500 g pepper')
    pepper = ingredient(a, root, 'Synthetic peppers')
    map_lines(a, root, purchases, pepper['id'], ['500'])
    manual = a.post(root+'/shopping-items/manual', json={'label': 'Original manual item', 'quantity': '2', 'unit': 'piece'}).json()
    path, plan = plan_for(a, root, purchases)
    result = recalc(a, path)
    generated = next(row for row in all_items(result) if not row['manual'])
    # The synchronization API supplies the checked mutation; this fixture represents a prior purchase.
    with Session(engine) as db, db.begin():
        item = db.get(ShoppingItem, UUID(generated['id']))
        item.purchased_qty, item.checked = D(500), True
        item.revision += 1
    meal = plan['meals'][0]
    patch = {'id': meal['id'], 'local_date': meal['local_date'], 'slot': meal['slot'], 'production_id': meal['production_id'],
             'recipe_version_id': meal['recipe_version_id'], 'diners': [{'guest_key': 'solo', 'portions': '1.5'}]}
    draft = a.patch(path, json={'expected_revision': plan['revision'], 'meals': [patch]}).json()
    new_path = root+'/plans/'+draft['id']
    assert a.post(new_path+'/confirm', json={'expected_revision': draft['revision']}).status_code == 200
    result = recalc(a, new_path)
    kept = next(row for row in all_items(result) if row['manual'])
    assert kept['id'] == manual['id'] and kept['label'] == 'Original manual item'
    generated = next(row for row in all_items(result) if not row['manual'])
    assert generated['purchased_qty'] == '500' and generated['outstanding_qty'] == '250' and not generated['checked']
    assert a.patch(root+f'/shopping-items/{manual["id"]}/manual', json={'expected_revision': manual['revision'], 'label': 'Original manual item', 'quantity': '3', 'unit': 'piece'}).status_code == 200
    assert a.delete(root+f'/shopping-items/{manual["id"]}/manual?expected_revision=1').status_code == 409


def test_shared_cross_week_production_never_adds_historical_snapshot_totals(imports_api):
    _, _, _, _, a = imports_api
    root, _, purchases = prepare(imports_api, '200 g tomatoes')
    tomato = ingredient(a, root)
    map_lines(a, root, purchases, tomato['id'], ['200'])
    sunday = {'local_date': '2027-01-03', 'slot': 'dinner', 'production_key': 'carry', 'recipe_version_id': purchases['recipe_version_id'],
              'diners': [{'guest_key': 'solo', 'portions': '1'}]}
    first_path, first = plan_for(a, root, purchases, [sunday], '2026-12-28')
    assert all_items(recalc(a, first_path))[0]['required_qty'] == '200'
    monday = {key: value for key, value in sunday.items() if key != 'production_key'}
    monday.update(local_date='2027-01-04', production_id=first['meals'][0]['production_id'])
    second_path, _ = plan_for(a, root, purchases, [monday])
    result = recalc(a, second_path)
    assert all_items(result)[0]['required_qty'] == '400'
    assert len(all_items(result)[0]['production_ids']) == 1
    assert a.get(first_path+'/shopping').json()['list_id'] == result['list_id']
    assert all_items(a.get(first_path+'/shopping').json())[0]['required_qty'] == '400'


def test_store_overrides_custom_order_and_revision_conflicts(imports_api):
    _, _, _, _, a = imports_api
    root, _, purchases = prepare(imports_api, '100 g tomatoes')
    tomato = ingredient(a, root, category='frozen')
    map_lines(a, root, purchases, tomato['id'], ['100'])
    store = a.post(root+'/stores', json={'name': 'User store'}).json()
    sections = [{'id': section['id'], 'label': section['label']} for section in store['sections']]
    sections.insert(0, {'label': 'Original custom aisle'})
    changed = a.patch(root+f'/stores/{store["id"]}', json={'expected_revision': store['revision'], 'name': store['name'], 'sections': sections})
    assert changed.status_code == 200, changed.text
    custom = changed.json()['sections'][0]
    location = a.put(root+f'/stores/{store["id"]}/products/{tomato["id"]}', json={'expected_revision': 0, 'section_id': custom['id']})
    assert location.status_code == 200, location.text
    path, _ = plan_for(a, root, purchases)
    result = recalc(a, path, store=store['id'])
    assert result['sections'][0]['label'] == 'Original custom aisle'
    assert result['sections'][0]['items'][0]['ingredient_id'] == tomato['id']
    assert not result['sections'][-1]['items']
    body = {'expected_revision': result['plan_revision'], 'expected_list_revision': result['revision']-1, 'store_id': store['id']}
    assert a.post(path+'/shopping/recalculate', json=body).status_code == 409


def test_concurrent_recalculations_and_all_household_boundaries(imports_api):
    _, _, ids, app, a = imports_api
    root, _, purchases = prepare(imports_api, '100 g tomatoes')
    tomato = ingredient(a, root)
    map_lines(a, root, purchases, tomato['id'], ['100'])
    path, plan = plan_for(a, root, purchases)
    b = client(app, 'b')
    body = {'expected_revision': plan['revision'], 'expected_list_revision': 0}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda api: api.post(path+'/shopping/recalculate', json=body), [a, b]))
    assert sorted(response.status_code for response in responses) == [200, 409]
    c = client(app, 'c')
    assert c.get(path+'/shopping').status_code == 404
    assert c.post(path+'/shopping/recalculate', json=body).status_code == 404
    assert c.get(root+'/stores').status_code == 404
    assert c.post(root+'/shopping-items/manual', json={'label': 'Foreign', 'quantity': '1', 'unit': 'g'}).status_code == 404
    foreign_store = c.post(f'/api/v1/households/{ids["y"]}/stores', json={'name': 'Other household'}).json()
    assert a.get(path+'/shopping?store_id='+foreign_store['id']).status_code == 404


def test_purchase_transferred_to_stock_is_not_credited_twice(imports_api):
    _, engine, _, _, a = imports_api
    root, _, purchases = prepare(imports_api, '500 g tomatoes')
    tomato = ingredient(a, root)
    map_lines(a, root, purchases, tomato['id'], ['500'])
    path, _ = plan_for(a, root, purchases)
    generated = all_items(recalc(a, path))[0]
    with Session(engine) as db, db.begin():
        item = db.get(ShoppingItem, UUID(generated['id']))
        item.purchased_qty, item.checked = D(500), True
        item.revision += 1
    stock = add_stock(a, root, tomato['id'], amount='200', shopping_item_id=generated['id'])
    result = recalc(a, path)
    item = all_items(result)[0]
    assert item['required_qty'] == '300' and item['purchased_qty'] == '300'
    assert item['stock_qty'] == '200' and item['outstanding_qty'] == '0'
    assert item['checked']
    assert add_stock(a, root, tomato['id'], amount='100')['shopping_item_id'] is None




def test_shared_production_fractional_meals_do_not_create_an_extra_package(imports_api):
    from datetime import date, timedelta
    _, _, _, _, a = imports_api
    root, recipe, purchases = prepare(imports_api, 'Synthetic one-gram input')
    item = ingredient(a, root, 'Synthetic fractional ingredient')
    map_lines(a, root, purchases, item['id'], ['1'])
    detail = a.get(root+'/recipes/'+recipe['id']).json()
    changed = a.patch(root+'/recipes/'+recipe['id'], json={
        'expected_revision': detail['revision'], 'overrides': {'servings': '18'}})
    assert changed.status_code == 200, changed.text
    store = a.post(root+'/stores', json={'name': 'Synthetic package boundary'}).json()
    configured = a.put(root+f'/stores/{store["id"]}/products/{item["id"]}', json={
        'expected_revision': 0, 'package_qty': '1', 'package_unit': 'g', 'section_id': None})
    assert configured.status_code == 200, configured.text
    meals = [{'local_date': str(date(2027, 1, 4)+timedelta(days=i//3)),
              'slot': ('breakfast', 'lunch', 'dinner')[i%3], 'production_key': 'one-batch',
              'recipe_version_id': purchases['recipe_version_id'],
              'diners': [{'guest_key': 'synthetic-guest', 'portions': '1'}]} for i in range(18)]
    path, _ = plan_for(a, root, purchases, meals)
    result = all_items(recalc(a, path, store=store['id']))
    assert len(result) == 1
    assert result[0]['required_qty'] == '1'
    assert result[0]['purchase_qty'] == '1' and result[0]['packages'] == 1

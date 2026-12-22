"""Actual-yield nutrition: recorded inputs over recorded output, pinned data only."""
from datetime import datetime, timezone
from decimal import Decimal as D
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.nutrition.actual import PlannedIngredient, RecordedComponent, actual_nutrition
from app.modules.nutrition.calculations import NutritionConflict, Profile
from app.modules.nutrition.components import component_batch
from app.modules.nutrition.calculations import Input
from app.modules.nutrition.models import NutrientProfile, RecipeIngredient
import pytest
from test_accounts import NOW, client
from test_actual_cooking import batch, completed, setup
from test_imports import imports_api  # noqa: F401
from test_inventory import component, ingredient
from test_shopping_api import add_stock

ONE = {metric: D(1) for metric in ('kcal', 'protein_g', 'fibre_g', 'carbs_g', 'fat_g')}


def planned(id='a', key='i:1', edible=D(150), purchase=D(200), kcal=D(100)):
    return PlannedIngredient('p:' + id, key, 'line ' + id, edible, Profile({'kcal': kcal}), True, purchase)


def test_recorded_quantity_scales_pinned_mass_and_divides_by_actual_output():
    result = actual_nutrition([planned()], {}, {'i:1': D(600)}, [], D(3), ONE)
    assert result.totals['kcal'] == D(450) and result.per_unit['kcal'] == D(150)
    assert result.totals['protein_g'] is None and result.known_totals['protein_g'] == 0
    assert result.unrecorded == () and result.unplanned == ()
    low = actual_nutrition([planned()], {}, {'i:1': D(600)}, [], D(2), ONE)
    assert low.per_unit['kcal'] == D(225)  # nominal yield never replaces the recorded output


def test_zero_output_keeps_absolute_totals_without_density():
    result = actual_nutrition([planned()], {}, {'i:1': D(200)}, [], D(0), ONE)
    assert result.totals['kcal'] == D(150) and result.per_unit['kcal'] is None


def test_unrecorded_planned_and_unplanned_inputs_leave_metrics_unknown():
    both = [planned('a'), planned('b', key='i:2', kcal=D(50))]
    missing = actual_nutrition(both, {}, {'i:1': D(200)}, [], D(1), ONE)
    assert missing.totals['kcal'] is None and missing.unrecorded == ('line b',) and missing.known_totals['kcal'] == 150
    extra = actual_nutrition([planned()], {}, {'i:1': D(200), 'i:9': D(5)}, [], D(1), ONE)
    assert extra.totals['kcal'] is None and extra.unplanned == ('i:9',)
    unconverted = actual_nutrition([planned()], {}, {'i:1': None}, [], D(1), ONE)
    assert unconverted.totals['kcal'] is None
    unscaled = actual_nutrition([planned(purchase=None)], {}, {'i:1': D(200)}, [], D(1), ONE)
    assert unscaled.totals['kcal'] is None


def test_repeated_ingredient_lines_share_the_recorded_total_and_zero_mass_lines_are_neutral():
    lines = [planned('a', edible=D(100), purchase=D(100)), planned('b', edible=D(100), purchase=D(300)), planned('c', key='i:2', edible=D(0), purchase=D(5), kcal=D(900))]
    result = actual_nutrition(lines, {}, {'i:1': D(400), 'i:2': D(5)}, [], D(1), ONE)
    assert result.totals['kcal'] == D(200)  # both lines scale by 400 / 400; zero edible mass adds nothing


def test_retention_must_be_reviewed_and_bounded():
    assert actual_nutrition([planned()], {}, {'i:1': D(200)}, [], D(1), {'kcal': D('.5')}).totals['kcal'] == D(75)
    assert actual_nutrition([planned()], {}, {'i:1': D(200)}, [], D(1), {}).totals['kcal'] is None
    with pytest.raises(NutritionConflict):
        actual_nutrition([planned()], {}, {'i:1': D(200)}, [], D(1), {'kcal': D(11)})
    with pytest.raises(NutritionConflict):
        actual_nutrition([planned()], {}, {}, [], D(-1), ONE)


def test_recorded_component_uses_its_batch_and_a_missing_planned_component_is_unknown():
    sauce = component_batch([Input('x', D(100), Profile({'kcal': D(100)}))], ONE, D(50))
    used = actual_nutrition([], {'k:s': 'sauce line'}, {}, [RecordedComponent('0', 'k:s', D(25), sauce)], D(1), ONE)
    assert used.totals['kcal'] == D(50) and used.unrecorded == ()
    absent = actual_nutrition([], {'k:s': 'sauce line'}, {}, [], D(1), ONE)
    assert absent.totals['kcal'] is None and absent.unrecorded == ('sauce line',)


def pin(engine, ids, food_id, edible='150', confirmed=True, kcal=100):
    with Session(engine) as db, db.begin():
        profile = NutrientProfile(household_id=ids['x'], ingredient_id=food_id, source='custom', source_version='synthetic-v1', source_label='Synthetic',
                                  basis_g=D(100), kcal=D(kcal), confirmed=True, updated_at=NOW)
        db.add(profile)
        db.flush()
        line = db.scalar(select(RecipeIngredient).where(RecipeIngredient.household_id == ids['x'], RecipeIngredient.ingredient_id == food_id))
        line.profile_id, line.edible_g, line.confirmed = profile.id, D(edible) if edible else None, confirmed
        line.revision += 1


def test_production_batch_uses_recorded_inputs_and_actual_servings(imports_api):
    _, engine, ids, _, _ = imports_api
    root, path, plan, stock, a = setup(imports_api)
    pin(engine, ids, stock['ingredient_id'])
    completed(a, root, batch(plan, stock, '2'))
    nutrition = a.get(root+'/cooking/batches').json()[0]['nutrition']
    assert nutrition['basis'] == 'actual_yield' and nutrition['unit'] == 'count' and nutrition['output_quantity'] == '2'
    assert nutrition['per_batch']['kcal'] == '450' and nutrition['per_unit']['kcal'] == '225'
    assert nutrition['per_unit']['protein_g'] is None and nutrition['status'] == 'partial'
    assert nutrition['unrecorded_inputs'] == [] and nutrition['coverage']['kcal']['complete']
    assert a.get(root+'/cooking/batches').json()[0]['nutrition'] == nutrition


def test_unpinned_or_unconfirmed_planned_input_stays_unknown(imports_api):
    _, engine, ids, _, _ = imports_api
    root, path, plan, stock, a = setup(imports_api)
    pin(engine, ids, stock['ingredient_id'], edible=None)
    completed(a, root, batch(plan, stock, '2'))
    nutrition = a.get(root+'/cooking/batches').json()[0]['nutrition']
    assert nutrition['per_batch']['kcal'] is None and nutrition['per_unit']['kcal'] is None and nutrition['status'] == 'unknown'
    assert nutrition['coverage']['kcal']['known_inputs'] == 0


def test_component_batch_uses_actual_yield_and_later_recipe_use_follows_that_density(imports_api):
    _, engine, ids, app, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    item = ingredient(a, root)
    with Session(engine) as db, db.begin():
        profile = NutrientProfile(household_id=ids['x'], ingredient_id=item['id'], source='custom', source_version='synthetic-v1', source_label='Synthetic',
                                  basis_g=D(100), kcal=D(100), confirmed=True, updated_at=NOW)
        db.add(profile)
        db.flush()
        profile_id = str(profile.id)
    sauce = component(a, root, item['id'], nutrient_retention={'kcal': '1'}, inputs=[
        {'ingredient_id': item['id'], 'raw_line': '1.2 kg tomatoes', 'purchase_qty': '1200', 'unit': 'g', 'confirmed': True, 'profile_id': profile_id, 'edible_g': '500'}])
    stock = add_stock(a, root, item['id'], '1200')
    app.state.clock = lambda: datetime(2027, 1, 6, 12, tzinfo=timezone.utc)
    a = client(app, 'a')
    body = {'client_operation_id': str(uuid4()), 'component_version_id': sauce['id'], 'expected_revision': sauce['revision'],
            'prepared_at': '2027-01-03T10:00:00Z', 'completed_at': '2027-01-03T11:00:00Z', 'actual_quantity': '300', 'unit': 'g',
            'inputs': [{'lot_id': stock['id'], 'expected_revision': stock['revision'], 'quantity': '600'}],
            'storage': {'since': '2027-01-03T11:00:00Z', 'not_required_confirmed': True, 'reviewed': True, 'rule_source': 'Synthetic reviewed no quantitative storage'},
            'output': {'prepared_at': '2027-01-03T10:00:00Z', 'available_at': '2027-01-03T11:00:00Z', 'deadline_policy': 'not_required',
                       'storage_confirmed': True, 'rule_source': 'Synthetic reviewed actual component'}}
    done = completed(a, root, body)
    nutrition = a.get(root+'/cooking/batches').json()[0]['nutrition']
    # Half of 1200 g purchased -> 250 g edible -> 250 kcal in 300 g actual output, not 400 g nominal.
    assert nutrition['per_batch']['kcal'] == '250' and nutrition['retention_reviewed']['kcal'] and not nutrition['retention_reviewed']['protein_g']
    assert D(nutrition['per_unit']['kcal']).quantize(D('.0001')) == D('0.8333')
    assert done['lot_id']


def test_recipe_batch_using_a_component_lot_follows_that_lots_recorded_density(imports_api):
    from test_shopping_api import plan_for, prepare
    _, engine, ids, app, a = imports_api
    root, _, purchases = prepare(imports_api, '200 g synthetic sauce')
    item = ingredient(a, root)
    with Session(engine) as db, db.begin():
        profile = NutrientProfile(household_id=ids['x'], ingredient_id=item['id'], source='custom', source_version='synthetic-v1', source_label='Synthetic',
                                  basis_g=D(100), kcal=D(100), confirmed=True, updated_at=NOW)
        db.add(profile)
        db.flush()
        profile_id = str(profile.id)
    sauce = component(a, root, item['id'], nutrient_retention={'kcal': '1'}, inputs=[
        {'ingredient_id': item['id'], 'raw_line': '1.2 kg tomatoes', 'purchase_qty': '1200', 'unit': 'g', 'confirmed': True, 'profile_id': profile_id, 'edible_g': '500'}])
    line = purchases['lines'][0]
    assert a.put(root+f'/recipe-ingredients/{line["id"]}/purchase', json={'expected_revision': line['revision'],
        'component_version_id': sauce['id'], 'quantity': '200', 'unit': 'g', 'confirmed': True}).status_code == 200
    meals = [{'local_date': '2027-01-04', 'slot': 'dinner', 'production_key': 'shared', 'recipe_version_id': purchases['recipe_version_id'],
              'diners': [{'guest_key': 'solo', 'portions': '2'}]}]
    path, plan = plan_for(a, root, purchases, meals)
    stock = add_stock(a, root, item['id'], '1200')
    app.state.clock = lambda: datetime(2027, 1, 6, 12, tzinfo=timezone.utc)
    a = client(app, 'a')
    output = {'prepared_at': '2027-01-03T10:00:00Z', 'available_at': '2027-01-03T11:00:00Z', 'deadline_policy': 'not_required',
              'storage_confirmed': True, 'rule_source': 'Synthetic reviewed actual food'}
    storage = {'since': '2027-01-03T11:00:00Z', 'not_required_confirmed': True, 'reviewed': True, 'rule_source': 'Synthetic reviewed no quantitative storage'}
    completed(a, root, {'client_operation_id': str(uuid4()), 'component_version_id': sauce['id'], 'expected_revision': sauce['revision'],
        'prepared_at': '2027-01-03T10:00:00Z', 'completed_at': '2027-01-03T11:00:00Z', 'actual_quantity': '300', 'unit': 'g',
        'inputs': [{'lot_id': stock['id'], 'expected_revision': stock['revision'], 'quantity': '600'}], 'storage': storage, 'output': output})
    lot = next(row for row in a.get(root+'/lots').json() if row['component_version_id'] == sauce['id'])
    plan['_production_revision'] = a.get(root+'/productions').json()[0]['revision']
    dish = batch(plan, lot, '2', '100')
    dish.update(prepared_at='2027-01-03T12:00:00Z', completed_at='2027-01-03T13:00:00Z')
    dish['output'].update(prepared_at='2027-01-03T12:00:00Z', available_at='2027-01-03T13:00:00Z')
    dish['storage']['since'] = '2027-01-03T13:00:00Z'
    completed(a, root, dish)
    records = {row['production_id'] is not None: row for row in a.get(root+'/cooking/batches').json()}
    nutrition = records[True]['nutrition']
    # 100 g of a lot made from 250 kcal in 300 g actual output: 83.33 kcal, 41.67 per recorded serving.
    assert D(nutrition['per_batch']['kcal']).quantize(D('.0001')) == D('83.3333') and D(nutrition['per_unit']['kcal']).quantize(D('.0001')) == D('41.6667')
    assert nutrition['unrecorded_inputs'] == [] and nutrition['unplanned_inputs'] == []


def consume_one(a, root, plan, quantity='1', **extra):
    food = a.get(root+'/cooking/finished-food').json()[0]
    event = plan['meals'][0]['event_id']
    body = {'client_operation_id': str(uuid4()), 'food_id': food['id'], 'expected_revision': food['revision'], 'expected_outcome_revision': 0,
            'quantity': quantity, 'at': '2027-01-04T18:00:00Z', 'close_meal': False, **extra}
    response = a.post(root+f'/meal-events/{event}/consumption', json=body)
    assert response.status_code == 201, response.text
    return event


def test_consumption_nutrition_sums_recorded_servings_of_the_actual_batch_without_splitting_diners(imports_api):
    _, engine, ids, _, _ = imports_api
    root, path, plan, stock, a = setup(imports_api)
    pin(engine, ids, stock['ingredient_id'])
    event = plan['meals'][0]['event_id']
    empty = a.get(root+f'/meal-events/{event}/nutrition').json()
    assert empty['status'] == 'none' and empty['totals']['kcal'] is None and empty['entries'] == [] and empty['consumed_quantity'] == '0'
    completed(a, root, batch(plan, stock, '2'))
    consume_one(a, root, plan, '1.5')
    view = a.get(root+f'/meal-events/{event}/nutrition').json()
    # 450 kcal over a recorded 2 servings -> 225 per serving; 1.5 servings eaten.
    assert view['basis'] == 'actual_consumption' and view['consumed_quantity'] == '1.5'
    assert view['totals']['kcal'] == '337.5' and view['totals']['protein_g'] is None and view['status'] == 'partial'
    assert view['coverage']['kcal'] == {'known_consumptions': 1, 'total_consumptions': 1, 'complete': True}
    assert not view['coverage']['protein_g']['complete'] and len(view['entries']) == 1
    assert a.get(root+f'/meal-events/{event}/nutrition').json() == view
    assert a.get(root+f'/meal-events/{uuid4()}/nutrition').status_code == 404


def test_unknown_batch_nutrition_makes_consumption_unknown_not_zero(imports_api):
    _, engine, ids, _, _ = imports_api
    root, path, plan, stock, a = setup(imports_api)
    pin(engine, ids, stock['ingredient_id'], edible=None)
    completed(a, root, batch(plan, stock, '2'))
    event = consume_one(a, root, plan)
    view = a.get(root+f'/meal-events/{event}/nutrition').json()
    assert view['status'] == 'unknown' and view['totals']['kcal'] is None and view['known_totals']['kcal'] == '0'
    assert view['coverage']['kcal']['known_consumptions'] == 0 and view['consumed_quantity'] == '1'

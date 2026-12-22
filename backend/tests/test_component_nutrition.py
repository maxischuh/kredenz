from decimal import Decimal as D
from sqlalchemy.orm import Session
import pytest

from app.modules.nutrition.calculations import Input, NutritionConflict, Profile, calculate
from app.modules.nutrition.components import component_batch, component_use
from app.modules.nutrition.models import NutrientProfile
from test_accounts import NOW
from test_effective_nutrition import mapped_recipe
from test_imports import imports_api  # noqa: F401


def profile(kcal=None, protein=None):
    return Profile({'kcal': kcal, 'protein_g': protein})


def sauce_inputs():
    return [Input('a', D(500), profile(D(100), D(10))), Input('b', D(100), profile(D(50), None))]


ALL = {'kcal': D(1), 'protein_g': D(1), 'fibre_g': D(1), 'carbs_g': D(1), 'fat_g': D(1)}


def test_batch_totals_are_absolute_and_unreviewed_retention_stays_unknown():
    batch = component_batch(sauce_inputs(), {'kcal': D('.9')}, D(400))
    assert batch.totals['kcal'] == D('.9') * D(550)
    assert batch.per_unit('kcal') == D('.9') * D(550) / 400
    assert batch.retention_reviewed['kcal'] and not batch.retention_reviewed['protein_g']
    assert batch.totals['protein_g'] is None and batch.known_totals['protein_g'] == D(50)
    reviewed = component_batch(sauce_inputs(), {**ALL}, D(400))
    assert reviewed.totals['protein_g'] is None and not reviewed.coverage['protein_g'].complete
    assert reviewed.coverage['protein_g'].known_inputs == 1 and reviewed.coverage['kcal'].complete


def test_invalid_retention_and_yield_are_rejected():
    for bad in (D(-1), D(11), D('NaN')):
        with pytest.raises(NutritionConflict):
            component_batch(sauce_inputs(), {'kcal': bad}, D(400))
    for bad in (D(0), D(-5)):
        with pytest.raises(NutritionConflict):
            component_batch(sauce_inputs(), ALL, bad)
    with pytest.raises(NutritionConflict):
        component_batch(sauce_inputs(), {'sodium': D(1)}, D(400))


def test_partial_use_scales_linearly_and_unknown_use_blocks_every_metric():
    batch = component_batch([Input('a', D(500), profile(D(100)))], ALL, D(400))
    used = calculate([component_use('u', D(200), batch, True)], D(2))
    assert used['kcal'].value == D(250) / 2 and used['protein_g'].value is None
    assert used['kcal'].coverage.complete and not used['protein_g'].coverage.complete
    blocked = calculate([component_use('u', D(200), batch, False)], D(2))
    assert blocked['kcal'].value is None
    assert calculate([component_use('u', None, None, True)], D(2))['kcal'].value is None


def make_component(a, root, ids, engine, retention=None, edible='500', pin=True, output='400'):
    item = a.post(root+'/ingredients', json={'name': 'Synthetic tomatoes', 'state': 'raw', 'category': 'produce'}).json()
    with Session(engine) as db, db.begin():
        row = NutrientProfile(household_id=ids['x'], ingredient_id=item['id'], source='custom', source_version='synthetic-v1', source_label='Synthetic',
                              basis_g=D(100), kcal=D(100), protein_g=D(10), confirmed=True, updated_at=NOW)
        db.add(row)
        db.flush()
        profile_id = str(row.id)
    body = {'name': 'Synthetic sauce', 'output_quantity': output, 'unit': 'g', 'preparation_variant': 'cooked', 'reuse_confirmed': True,
            'nutrient_retention': {'kcal': '1', 'protein_g': '1'} if retention is None else retention,
            'inputs': [{'ingredient_id': item['id'], 'raw_line': '1.2 kg tomatoes', 'purchase_qty': '1200', 'unit': 'g', 'confirmed': True,
                        'edible_g': edible, **({'profile_id': profile_id} if pin else {})}]}
    return a.post(root+'/components', json=body), item, profile_id


def test_component_use_replaces_its_source_line_once_and_keeps_purchase_separate(imports_api):
    _, engine, ids, _, a = imports_api
    path, recipe_id = mapped_recipe(imports_api)
    root = f'/api/v1/households/{ids["x"]}'
    response, _, profile_id = make_component(a, root, ids, engine)
    assert response.status_code == 201, response.text
    source = response.json()
    assert source['inputs'][0]['profile_id'] == profile_id and source['inputs'][0]['edible_g'] == '500'
    assert source['inputs'][0]['purchase_qty'] == '1200'
    nutrition = source['nutrition']
    assert nutrition['per_batch']['kcal'] == '500' and nutrition['per_batch']['protein_g'] == '50'
    assert nutrition['per_unit']['kcal'] == '1.25' and nutrition['per_batch']['fibre_g'] is None
    assert nutrition['status'] == 'partial' and nutrition['retention_reviewed']['kcal'] and not nutrition['retention_reviewed']['fibre_g']
    before = a.get(path).json()['nutrition']
    assert before['kcal'] == '250' and before['protein_g'] == '25'
    line = a.get(root+f'/recipes/{recipe_id}/purchases').json()['lines'][0]
    mapped = a.put(root+f'/recipe-ingredients/{line["id"]}/purchase', json={
        'expected_revision': line['revision'], 'component_version_id': source['id'], 'quantity': '200', 'unit': 'g', 'confirmed': True})
    assert mapped.status_code == 200, mapped.text
    after = a.get(path).json()['nutrition']
    # Replaced 200 g line (300 kcal, 20 g protein) is not added again: (250 + 200) / 2 and (25 + 30) / 2.
    assert after['kcal'] == '225' and after['protein_g'] == '27.5'
    assert after['coverage']['kcal']['known_inputs'] == 2 and after['coverage']['kcal']['total_inputs'] == 2
    # Fibre, carbohydrate and fat are genuinely unknown for this component; kcal/protein need no review.
    assert [item['missing_metrics'] for item in after['component_reviews']] == [['fibre_g', 'carbs_g', 'fat_g']]
    assert after['component_reviews'][0]['retention_unreviewed'] == ['fibre_g', 'carbs_g', 'fat_g']
    assert after['component_reviews'][0]['unconfirmed'] is False
    assert a.get(path).json()['nutrition'] == after


def test_unreviewed_retention_unconfirmed_use_and_missing_pins_stay_unknown(imports_api):
    _, engine, ids, _, a = imports_api
    path, recipe_id = mapped_recipe(imports_api)
    root = f'/api/v1/households/{ids["x"]}'
    response, _, _ = make_component(a, root, ids, engine, retention={'kcal': '1'})
    source = response.json()
    assert source['nutrition']['per_batch']['protein_g'] is None and source['nutrition']['known_per_batch']['protein_g'] == '50'
    line = a.get(root+f'/recipes/{recipe_id}/purchases').json()['lines'][0]
    assert a.put(root+f'/recipe-ingredients/{line["id"]}/purchase', json={
        'expected_revision': line['revision'], 'component_version_id': source['id'], 'quantity': '200', 'unit': 'g', 'confirmed': True}).status_code == 200
    view = a.get(path).json()['nutrition']
    assert view['kcal'] == '225' and view['protein_g'] is None
    review = view['component_reviews'][0]
    assert 'protein_g' in review['retention_unreviewed'] and 'protein_g' in review['missing_metrics'] and 'kcal' not in review['missing_metrics']
    unpinned, _, _ = make_component(a, root, ids, engine, pin=False)
    assert unpinned.json()['nutrition']['per_batch']['kcal'] is None
    assert unpinned.json()['nutrition']['status'] == 'unknown'
    missing_mass, _, _ = make_component(a, root, ids, engine, edible=None)
    assert missing_mass.json()['nutrition']['per_batch']['kcal'] is None
    line = a.get(root+f'/recipes/{recipe_id}/purchases').json()['lines'][0]
    assert a.put(root+f'/recipe-ingredients/{line["id"]}/purchase', json={
        'expected_revision': line['revision'], 'component_version_id': source['id'], 'quantity': '200', 'unit': 'g', 'confirmed': False}).status_code == 200
    unconfirmed = a.get(path).json()['nutrition']
    assert unconfirmed['kcal'] is None and unconfirmed['component_reviews'][0]['unconfirmed'] is True


def test_component_pin_validation_and_household_boundary(imports_api):
    _, engine, ids, _, a = imports_api
    mapped_recipe(imports_api)
    root = f'/api/v1/households/{ids["x"]}'
    response, item, profile_id = make_component(a, root, ids, engine)
    other = a.post(root+'/ingredients', json={'name': 'Other', 'state': 'raw', 'category': 'produce'}).json()
    body = {'name': 'Bad', 'output_quantity': '10', 'unit': 'g', 'preparation_variant': 'x',
            'inputs': [{'ingredient_id': other['id'], 'raw_line': 'x', 'profile_id': profile_id, 'edible_g': '5'}]}
    mismatch = a.post(root+'/components', json=body)
    assert mismatch.status_code == 422 and mismatch.json()['error']['code'] == 'PROFILE_INGREDIENT_MISMATCH'
    body['inputs'][0].pop('ingredient_id')
    assert a.post(root+'/components', json=body).status_code == 422
    body['inputs'][0].update(ingredient_id=other['id'], profile_id='00000000-0000-4000-8000-000000000000')
    assert a.post(root+'/components', json=body).status_code == 404
    body['inputs'][0].pop('profile_id')
    for bad in ({'kcal': '11'}, {'kcal': '-1'}, {'sodium': '1'}):
        assert a.post(root+'/components', json={**body, 'nutrient_retention': bad}).status_code == 422
    assert a.post(root+'/components', json={**body, 'inputs': [{**body['inputs'][0], 'edible_g': '-1'}]}).status_code == 422

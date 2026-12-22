import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal as D
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.inventory.models import Allocation, Component, ComponentVersion, Lot
from app.modules.nutrition.models import RecipeIngredient
from app.modules.plans.models import Production
from test_accounts import NOW, client
from test_import_parser import FIXTURE
from test_imports import imports_api, upload


def ingredient(a, root, name='Synthetic tomatoes', **fields):
    response = a.post(root+'/ingredients', json={'name': name, 'state': 'raw', 'category': 'produce', **fields})
    assert response.status_code == 201, response.text
    return response.json()


def component(a, root, iid, **fields):
    response = a.post(root+'/components', json={
        'name': 'Synthetic sauce', 'output_quantity': '1000', 'unit': 'g', 'preparation_variant': 'cooked-diced-unseasoned',
        'allergens': [], 'reuse_confirmed': True, 'storage_notes': 'Synthetic confirmed reuse, not an expiry rule',
        'inputs': [{'ingredient_id': iid, 'raw_line': '1.2 kg tomatoes', 'purchase_qty': '1200', 'unit': 'g', 'confirmed': True}], **fields})
    assert response.status_code == 201, response.text
    return response.json()


def imported(a, ids):
    raw = json.loads(FIXTURE.read_bytes())
    assert upload(a, ids['x'], json.dumps(raw)).status_code == 201
    root = f'/api/v1/households/{ids["x"]}'
    recipe = a.get(root+'/recipes').json()['items'][0]
    return raw, root, recipe, a.get(root+f'/recipes/{recipe["id"]}/purchases').json()


def test_purchase_quantity_is_independent_of_edible_weight_and_nutrition(imports_api):
    _, engine, ids, _, a = imports_api
    _, root, recipe, view = imported(a, ids)
    item = ingredient(a, root)
    line = view['lines'][0]
    assert not line['confirmed'] and line['quantity'] is None
    path = root+f'/recipe-ingredients/{line["id"]}/purchase'
    body = {'expected_revision': line['revision'], 'ingredient_id': item['id'], 'quantity': '1.2500', 'unit': 'kg', 'confirmed': True}
    saved = a.put(path, json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()['lines'][0]['quantity'] == '1.25'
    assert saved.json()['lines'][0]['confirmed'] is True
    assert a.put(path, json=body).status_code == 409
    nutrition = a.get(root+f'/recipes/{recipe["id"]}/nutrition').json()
    assert nutrition['calculated']['kcal'] is None
    assert not nutrition['ingredients'][0]['confirmed'] and nutrition['ingredients'][0]['edible_g'] is None
    with Session(engine) as db:
        row = db.get(RecipeIngredient, UUID(line['id']))
        assert row.purchase_confirmed and not row.confirmed and row.profile_id is None


def test_component_versions_are_explicit_and_reimports_preserve_only_reviewed_unchanged_bases(imports_api):
    _, _, ids, _, a = imports_api
    raw, root, recipe, view = imported(a, ids)
    source = component(a, root, ingredient(a, root)['id'])
    line = view['lines'][0]
    response = a.put(root+f'/recipe-ingredients/{line["id"]}/purchase', json={
        'expected_revision': line['revision'], 'component_version_id': source['id'], 'quantity': '600', 'unit': 'g', 'confirmed': True})
    assert response.status_code == 200, response.text
    assert response.json()['lines'][0]['component_version_id'] == source['id']
    assert response.json()['lines'][0]['ingredient_id'] is None
    raw['title'] = 'Changed title only'
    assert upload(a, ids['x'], json.dumps(raw)).json()['updated'] == 1
    current = a.get(root+f'/recipes/{recipe["id"]}/purchases').json()
    assert current['lines'][0]['confirmed'] and current['lines'][0]['component_version_id'] == source['id']
    assert current['lines'][0]['id'] != line['id']
    old_form = a.put(root+f'/recipe-ingredients/{line["id"]}/purchase', json={
        'expected_revision': line['revision']+1, 'component_version_id': source['id'], 'quantity': '600', 'unit': 'g', 'confirmed': True})
    assert old_form.status_code == 409 and old_form.json()['error']['code'] == 'SOURCE_VERSION_CHANGED'
    raw['yield'] = '7 Portionen'
    assert upload(a, ids['x'], json.dumps(raw)).json()['updated'] == 1
    changed = a.get(root+f'/recipes/{recipe["id"]}/purchases').json()
    assert not changed['lines'][0]['confirmed']
    assert changed['lines'][0]['quantity'] == '600'
    assert changed['lines'][0]['component_version_id'] == source['id']


def test_household_boundaries_cover_definitions_mapping_and_lots(imports_api):
    _, _, ids, app, a = imports_api
    _, root, recipe, view = imported(a, ids)
    item = ingredient(a, root)
    source = component(a, root, item['id'])
    c = client(app, 'c')
    for path in ('/components', '/lots', f'/recipes/{recipe["id"]}/purchases', f'/ingredients/{item["id"]}/conversion'):
        assert c.get(root+path).status_code == 404
    other = f'/api/v1/households/{ids["y"]}'
    assert c.get(other+'/components').json() == []
    assert c.post(other+'/lots', json={'ingredient_id': item['id'], 'quantity': '100', 'unit': 'g', 'available_at': NOW.isoformat()}).status_code == 404
    assert c.post(other+'/components', json={
        'name': 'Foreign reference', 'output_quantity': '100', 'unit': 'g', 'preparation_variant': 'raw',
        'inputs': [{'ingredient_id': item['id'], 'raw_line': 'foreign'}]}).status_code == 404
    assert c.post(other+'/lots', json={'component_version_id': source['id'], 'quantity': '100', 'unit': 'g', 'available_at': NOW.isoformat()}).status_code == 404
    assert c.put(other+f'/recipe-ingredients/{view["lines"][0]["id"]}/purchase', json={'expected_revision': 1}).status_code == 404


def test_local_time_choices_and_single_ingredient_reads_are_household_scoped(imports_api):
    _, _, ids, app, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    item = ingredient(a, root)
    assert a.get(root+f'/ingredients/{item["id"]}').json()['id'] == item['id']
    choices = a.post(root+'/local-time-options', json={'local_time': '2027-10-31T02:30'})
    assert choices.status_code == 200 and choices.json() == {'timezone': 'Europe/Berlin', 'choices': ['2027-10-31T02:30:00+02:00', '2027-10-31T02:30:00+01:00']}
    assert a.post(root+'/local-time-options', json={'local_time': '2027-03-28T02:30'}).json()['choices'] == []
    assert a.post(root+'/local-time-options', json={'local_time': '2027-02-29T02:30'}).status_code == 422
    c = client(app, 'c')
    assert c.post(root+'/local-time-options', json={'local_time': '2027-10-31T02:30'}).status_code == 404
    assert c.get(f'/api/v1/households/{ids["y"]}/ingredients/{item["id"]}').status_code == 404


def test_lot_history_deadline_and_state_are_explicit_and_revisioned(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    item = ingredient(a, root)
    body = {'ingredient_id': item['id'], 'quantity': '150', 'unit': 'g', 'available_at': NOW.isoformat(),
            'best_before': (NOW+timedelta(days=2)).isoformat()}
    created = a.post(root+'/lots', json=body)
    assert created.status_code == 201, created.text
    lot = created.json()
    assert lot['deadline_policy'] == 'unknown' and lot['use_by'] is None
    assert not lot['storage_confirmed'] and lot['reserved_qty'] == '0'
    assert a.put(root+f'/lots/{lot["id"]}', json={**body, 'expected_revision': 999}).status_code == 409
    body.update(storage_confirmed=True, rule_source='Synthetic explicit package instruction', deadline_policy='exclusive', use_by=(NOW+timedelta(days=1)).isoformat())
    updated = a.put(root+f'/lots/{lot["id"]}', json={**body, 'expected_revision': 1})
    assert updated.status_code == 200, updated.text
    assert updated.json()['revision'] == 2
    assert updated.json()['best_before'] != updated.json()['use_by']
    assert a.post(root+'/lots', json={**body, 'rule_source': ''}).status_code == 422
    assert a.post(root+'/lots', json={**body, 'available_at': '2027-01-04T12:00:00'}).status_code == 422
    assert a.post(root+'/lots', json={**body, 'thawed_at': NOW.isoformat()}).status_code == 422
    assert a.post(root+'/lots', json={**body, 'deadline_policy': 'not_required'}).status_code == 422
    sauce = component(a, root, item['id'])
    invalid = a.post(root+'/lots', json={'component_version_id': sauce['id'], 'quantity': '100', 'unit': 'g',
        'available_at': NOW.isoformat(), 'prepared_at': (NOW+timedelta(hours=1)).isoformat()})
    assert invalid.status_code == 422 and invalid.json()['error']['code'] == 'INVALID_STOCK_HISTORY'


def test_unit_conversion_requires_explicit_review_and_one_ingredient_identity(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    item = ingredient(a, root)
    path = root+f'/ingredients/{item["id"]}/conversion'
    assert a.get(path).json() is None
    body = {'expected_revision': 0, 'source_qty': '1', 'source_unit': 'piece', 'target_qty': '125', 'target_unit': 'g', 'confirmed': False}
    assert a.put(path, json=body).json()['confirmed'] is False
    assert a.put(path, json=body).status_code == 409
    updated = a.put(path, json={**body, 'expected_revision': 1, 'confirmed': True})
    assert updated.status_code == 200 and updated.json()['revision'] == 2
    assert a.put(path, json={**body, 'expected_revision': 2, 'source_unit': 'kg'}).status_code == 422


def test_database_constraints_reject_cross_household_lots_and_overallocation(imports_api):
    _, engine, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    item = ingredient(a, root)
    lot = a.post(root+'/lots', json={'ingredient_id': item['id'], 'quantity': '150', 'unit': 'g', 'available_at': NOW.isoformat()}).json()
    with Session(engine) as db, db.begin():
        production = Production(household_id=ids['x'], manual_title='Synthetic production', yield_portions=D(1), updated_at=NOW)
        db.add(production)
        db.flush()
        pid = production.id
        db.add(Allocation(household_id=ids['x'], lot_id=UUID(lot['id']), production_id=pid, need_key='a', quantity=D(100), updated_at=NOW))
    with pytest.raises(IntegrityError, match='Active reservations exceed stock'):
        with Session(engine) as db, db.begin():
            db.add(Allocation(household_id=ids['x'], lot_id=UUID(lot['id']), production_id=pid, need_key='b', quantity=D(51), updated_at=NOW))
    with pytest.raises(IntegrityError, match='active reservations'):
        with Session(engine) as db, db.begin():
            db.get(Lot, UUID(lot['id'])).quantity = D(99)
    with pytest.raises(IntegrityError):
        with Session(engine) as db, db.begin():
            db.add(Lot(household_id=ids['y'], ingredient_id=UUID(item['id']), quantity=D(1), unit='g', available_at=NOW, updated_at=NOW))
    with pytest.raises(IntegrityError):
        with Session(engine) as db, db.begin():
            db.add(Lot(household_id=ids['x'], ingredient_id=UUID(item['id']), component_version_id=uuid4(), quantity=D(1), unit='g', available_at=NOW, updated_at=NOW))
    def reserve(key):
        try:
            with Session(engine) as db, db.begin():
                db.add(Allocation(household_id=ids['x'], lot_id=UUID(lot['id']), production_id=pid, need_key=key, quantity=D(40), updated_at=NOW))
            return True
        except IntegrityError:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(reserve, ['concurrent-a', 'concurrent-b'])) == [False, True]


def test_populated_0008_upgrade_and_empty_task08_downgrade_preserve_reviewed_purchase(pg_settings):
    import os
    from pathlib import Path
    import subprocess
    import sys
    from app.core.database import create_database_engine
    from app.modules.recipes.models import Recipe, RecipeVersion
    from conftest import migrate
    from test_accounts import seed_before_username_links
    migrate(pg_settings, '0008')
    engine = create_database_engine(pg_settings)
    try:
        ids = seed_before_username_links(engine)
        with Session(engine) as db, db.begin():
            record = Recipe(household_id=ids['x'], source='mela', source_key='synthetic-inventory-migration', updated_at=NOW)
            db.add(record)
            db.flush()
            version = RecipeVersion(household_id=ids['x'], recipe_id=record.id, digest='b'*64, raw_ref='originals/synthetic.json',
                                    title='Synthetic stock migration', servings=1, ingredients_raw='150 g synthetic', updated_at=NOW)
            db.add(version)
            db.flush()
            record.current_version_id = version.id
            iid, line_id = uuid4(), uuid4()
            db.execute(text("INSERT INTO ingredients (id,household_id,revision,updated_at,identity_key,canonical_name,state,default_unit,category) VALUES (:id,:household,1,:now,'synthetic-migration','Synthetic','raw','g','produce')"), {'id': iid, 'household': ids['x'], 'now': NOW})
            db.execute(text('INSERT INTO recipe_ingredients (id,household_id,revision,updated_at,recipe_version_id,position,raw_line,ingredient_id,purchase_qty,purchase_unit,confirmed) VALUES (:id,:household,1,:now,:version,0,\'150 g synthetic\',:ingredient,150,\'g\',true)'),
                       {'id': line_id, 'household': ids['x'], 'now': NOW, 'version': version.id, 'ingredient': iid})
        migrate(pg_settings)
        with Session(engine) as db:
            assert db.get(RecipeIngredient, line_id).purchase_confirmed
        environment = {**os.environ, 'POSTGRES_HOST': pg_settings.host, 'POSTGRES_PORT': str(pg_settings.port), 'POSTGRES_DB': pg_settings.db,
                       'POSTGRES_USER': pg_settings.user, 'POSTGRES_PASSWORD': 'synthetic'}
        subprocess.run([sys.executable, '-m', 'alembic', 'downgrade', '0008'], cwd=Path(__file__).resolve().parents[1], env=environment, check=True, capture_output=True)
        migrate(pg_settings)
        with Session(engine) as db:
            assert db.get(RecipeIngredient, line_id).purchase_qty == 150
            assert db.get(RecipeIngredient, line_id).purchase_confirmed
    finally:
        engine.dispose()

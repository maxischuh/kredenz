"""The demo household: a fixed library, a partner who votes, and a reset that touches nothing else."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import Base
from app.modules.accounts.models import Household, User
from app.modules.demo.partner import opinion
from app.modules.demo.service import recipe_file
from app.modules.imports.recipe_format import RecipeEntry, read_entries
from app.modules.rounds.dealing import deal_size
from app.modules.plans.needs import DEFAULTS
from test_accounts import ORIGIN
from test_imports import imports_api, upload  # noqa: F401
from test_import_parser import FIXTURE
from test_week_flow import WEEK, begin, save_needs, swipe, week


def rows(engine):
    with Session(engine) as db:
        return {table.name: db.scalar(select(func.count()).select_from(table)) for table in Base.metadata.sorted_tables}


@pytest.fixture
def demo(imports_api):
    settings, engine, ids, app, a = imports_api
    upload(a, ids['x'], FIXTURE.read_bytes())
    before = rows(engine)
    files = set((settings.data_dir).rglob('*'))
    admin = TestClient(app, base_url='https://testserver', headers=ORIGIN)
    assert admin.get('/api/v1/admin/demo').json() == {'login': None, 'household_id': None}
    started = admin.post('/api/v1/admin/demo', json={'language': 'en'})
    assert started.status_code == 201 and started.json()['login'] == 'demo', started.text
    person = TestClient(app, base_url='https://testserver', headers=ORIGIN)
    session = person.post('/api/v1/sessions', json={'login': 'demo'}).json()
    person.headers['x-csrf-token'] = session['csrf_token']
    return admin, person, engine, settings, before, files, ids


def root(person):
    household = person.get('/api/v1/me').json()['households'][0]
    assert household['demo'] is True
    return '/api/v1/households/'+household['id']


@pytest.mark.parametrize('language', ['de', 'en'])
def test_demo_recipes_are_valid_and_fill_a_default_vote(language):
    entries = [RecipeEntry.model_validate(raw) for raw in read_entries(recipe_file(language))]
    counts = {kind: sum(entry.dish_types == [kind] for entry in entries) for kind in ('main', 'side', 'breakfast', 'snack', 'dessert')}
    assert len({entry.title for entry in entries}) == len(entries) == 42
    assert counts['main'] >= deal_size(DEFAULTS['mains'], 2) and all(count >= 4 for count in counts.values())


def test_partner_answers_only_after_the_person_is_done(demo):
    _, person, *_ = demo
    api = root(person)
    path = begin(person, api)
    first = person.get(path).json()
    assert len(first['membership_ids']) == 2 and first['status'] == 'vote'
    for _ in range(3):
        card = person.get(path).json()['queue'][0]
        person.put(f'{path}/votes/{card["recipe"]["id"]}', json={'choice': 'yes'})
    assert all(group['found'] == [] for group in person.get(path).json()['groups'])
    swipe(person, path)
    # One person alone reaches a decision: the week is covered or the cards ran out.
    done = person.get(path).json()
    assert done['status'] in ('ready', 'short') and done['progress']['complete'] is True
    assert any(group['found'] for group in done['groups'])
    filled = person.post(path+'/plan')
    assert filled.status_code == 201, filled.text


def test_opinions_differ_between_votes_but_not_within_one():
    assert [opinion('a', card) for card in range(200)] == [opinion('a', card) for card in range(200)] != [opinion('b', card) for card in range(200)]
    assert {opinion('a', card) for card in range(200)} == {'favorite', 'yes', 'maybe', 'no'}


def test_reset_and_stop_leave_no_trace_and_real_data_alone(demo):
    admin, person, engine, settings, before, files, ids = demo
    api = root(person)
    save_needs(person, api, mains=2, sides=1)
    path = begin(person, api)
    while person.get(path).json()['status'] == 'vote':
        swipe(person, path)
        if person.get(path).json()['more_available']:
            person.post(path+'/more')
    plan = person.post(path+'/plan').json()['plan']
    confirmed = person.post(f'{api}/plans/{plan["id"]}/confirm', json={'expected_revision': plan['revision']}).json()
    assert person.post(f'{api}/plans/{plan["id"]}/shopping/recalculate', json={'expected_revision': confirmed['revision'], 'expected_list_revision': 0}).status_code == 200
    # The person stays signed in and finds an untouched first day.
    assert admin.post('/api/v1/admin/demo', json={'language': 'de'}).status_code == 201
    fresh = root(person)
    assert fresh != api and person.get(api+'/recipes').status_code == 404
    assert person.get(fresh+'/recipes').json()['total'] == 42 and person.get(fresh+'/week-needs').json()['mains'] == 7
    assert week(person, fresh)['round'] is None and person.get(fresh+'/plans').json() == []
    assert person.get('/api/v1/me').json()['ui_language'] == 'de'
    assert admin.delete('/api/v1/admin/demo').status_code == 204
    assert person.get('/api/v1/me').status_code == 401
    assert rows(engine) == before and set(settings.data_dir.rglob('*')) == files
    assert admin.delete('/api/v1/admin/demo').status_code == 204


def test_demo_and_real_people_stay_apart(demo):
    admin, person, engine, _, _, _, ids = demo
    assert 'demo-partner' not in admin.get('/api/v1/users').text
    assert [user['login'] for user in admin.get('/api/v1/users').json() if user['demo']] == ['demo']
    assert 'Demo' not in [household['name'] for household in admin.get('/api/v1/admin/households').json()]
    demo_id = person.get('/api/v1/me').json()['households'][0]['id']
    for household, login in ((ids['x'], 'demo'), (demo_id, 'synthetic-c')):
        response = admin.post(f'/api/v1/admin/households/{household}/members', json={'login': login})
        assert response.status_code == 409 and response.json()['error']['code'] == 'DEMO_ONLY'
    assert TestClient(admin.app, base_url='https://testserver').post('/api/v1/admin/demo', json={'language': 'de'}).status_code == 403


def test_a_taken_name_is_left_to_its_owner(imports_api):
    _, engine, _, _, a = imports_api
    assert a.post('/api/v1/admin/users', json={'login': 'demo'}).status_code == 201
    assert a.post('/api/v1/admin/demo', json={'language': 'en'}).json()['login'] == 'demo-2'
    a.delete('/api/v1/admin/demo')
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(User).where(User.login_normalized.like('demo%'))) == 1
        assert db.scalar(select(func.count()).select_from(Household).where(Household.demo)) == 0


def test_administration_sets_the_weekly_amounts(imports_api):
    _, _, ids, app, a = imports_api
    admin = TestClient(app, base_url='https://testserver', headers=ORIGIN)
    path = f'/api/v1/admin/households/{ids["x"]}/week-needs'
    needs = admin.get(path).json()
    assert needs['swipes'] == {'least': 18, 'most': 36} and needs['members'] == 2
    body = {key: value for key, value in needs.items() if key not in ('revision', 'members', 'swipes')} | {'expected_revision': 0, 'mains': 4, 'sides': 1}
    assert admin.put(path, json=body).json()['swipes'] == {'least': 6+2+3+2+2, 'most': 30}
    assert a.get(f'/api/v1/households/{ids["x"]}/week-needs').json()['sides'] == 1
    assert admin.put(path, json=body).status_code == 409
    assert admin.get(path.replace(str(ids['x']), '00000000-0000-4000-8000-000000000000')).status_code == 404
    assert TestClient(app, base_url='https://testserver').put(path, json=body).status_code == 403

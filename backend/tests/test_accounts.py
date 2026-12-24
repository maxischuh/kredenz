from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import COOKIE_NAME, token_digest
from app.main import create_app
from app.modules.accounts.models import Base, Household, LoginSession, Membership, User
from app.modules.accounts.service import create_household, create_user, add_member
from conftest import migrate

NOW = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
ORIGIN = {'origin': 'https://testserver'}


def seed(engine):
    with Session(engine) as db, db.begin():
        a, b, c = [create_user(db, name, NOW) for name in ['synthetic-a', 'synthetic-b', 'synthetic-c']]
        x = create_household(db, 'Testhaushalt X', a.login_normalized, 'Europe/Berlin', NOW)
        y = create_household(db, 'Testhaushalt Y', c.login_normalized, 'Europe/Berlin', NOW)
        bx = add_member(db, x.id, b.login_normalized, NOW)
        ax = db.scalar(select(Membership).where(Membership.household_id == x.id, Membership.user_id == a.id))
        return {'a': a.id, 'b': b.id, 'c': c.id, 'x': x.id, 'y': y.id, 'ax': ax.id, 'bx': bx.id}


def seed_before_username_links(engine):
    """Seed a schema older than 0023, whose required columns the current models no longer fill."""
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE users ALTER password_hash SET DEFAULT '!'"))
        connection.execute(text("ALTER TABLE memberships ALTER role SET DEFAULT 'member'"))
        # Creating a user reads the default language, which arrives with 0026.
        connection.execute(text("CREATE TABLE installation (id integer PRIMARY KEY, default_language varchar(2), updated_at timestamptz)"))
        connection.execute(text("INSERT INTO installation VALUES (1, 'en', now())"))
        # The demo marks arrive with 0027.
        connection.execute(text('ALTER TABLE users ADD demo varchar(10)'))
        connection.execute(text('ALTER TABLE households ADD demo boolean'))
        # Joining a household looks at the colors of housemates, which arrive with 0024.
        connection.execute(text('CREATE TABLE user_avatars (id uuid, revision integer, updated_at timestamptz, user_id uuid, color varchar(10), picture_id uuid, picture bytea)'))
    ids = seed(engine)
    with engine.begin() as connection:
        connection.execute(text('DROP TABLE installation'))
        connection.execute(text('DROP TABLE user_avatars'))
        connection.execute(text('ALTER TABLE users DROP demo'))
        connection.execute(text('ALTER TABLE households DROP demo'))
    return ids


def client(app, name):
    result = TestClient(app, base_url='https://testserver')
    response = result.post('/api/v1/sessions', json={'login': 'synthetic-' + name}, headers=ORIGIN)
    assert response.status_code == 200
    result.headers.update({**ORIGIN, 'x-csrf-token': response.json()['csrf_token']})
    return result


def test_household_acceptance_and_cookie_revocation(account_db):
    settings, engine = account_db
    ids = seed(engine)
    app = create_app(settings, clock=lambda: NOW)
    a, b, c = [client(app, name) for name in ['a', 'b', 'c']]
    path = f'/api/v1/households/{ids["x"]}/members'
    admin = f'/api/v1/admin/households/{ids["x"]}/members'
    assert TestClient(app).get(path).status_code == 401
    assert c.get(path).status_code == 404
    assert c.get(f'/api/v1/households/{ids["y"]}/members').status_code == 200
    assert len(a.get(path).json()) == 2
    assert a.delete(admin + '/' + str(ids['bx'])).status_code == 204
    assert b.get(path).status_code == 404
    assert b.get('/api/v1/me').json()['households'] == []
    rejoined = a.post(admin, json={'login': ' SYNTHETIC-B '})
    assert rejoined.status_code == 201
    assert rejoined.json()['membership_id'] != str(ids['bx'])
    with Session(engine) as db:
        assert db.get(Membership, ids['bx']).left_at == NOW
    assert b.get(path).status_code == 200
    raw = b.cookies.get(COOKIE_NAME)
    with Session(engine) as db:
        session = db.scalar(select(LoginSession).where(LoginSession.token_digest == token_digest(raw)))
        assert session.token_digest != raw
    assert b.delete('/api/v1/sessions/current').status_code == 204
    replay = TestClient(app, base_url='https://testserver')
    replay.cookies.set(COOKIE_NAME, raw)
    assert replay.get('/api/v1/me').status_code == 401
    assert a.get('/api/v1/me').headers['cache-control'] == 'no-store'


def test_username_opens_a_session_and_switching_replaces_it(account_db):
    settings, engine = account_db
    ids = seed(engine)
    app = create_app(settings, clock=lambda: NOW)
    browser = TestClient(app, base_url='https://testserver', headers=ORIGIN)
    assert [user['login'] for user in browser.get('/api/v1/users').json()] == ['synthetic-a', 'synthetic-b', 'synthetic-c']
    unknown = browser.post('/api/v1/sessions', json={'login': 'nobody'})
    assert unknown.status_code == 404 and unknown.json()['error']['code'] == 'USER_NOT_FOUND'
    assert browser.get('/api/v1/me').status_code == 401
    assert browser.post('/api/v1/sessions', json={'login': ' Synthetic-A '}).status_code == 200
    me = browser.get('/api/v1/me').json()
    assert (me['user_id'], me['login']) == (str(ids['a']), 'synthetic-a')
    first = browser.cookies.get(COOKIE_NAME)
    # An unknown name keeps the current user; a known one replaces and revokes the old session.
    assert browser.post('/api/v1/sessions', json={'login': 'nobody'}).status_code == 404
    assert browser.get('/api/v1/me').json()['login'] == 'synthetic-a'
    assert browser.post('/api/v1/sessions', json={'login': 'synthetic-c'}).status_code == 200
    assert browser.get('/api/v1/me').json()['login'] == 'synthetic-c'
    replay = TestClient(app, base_url='https://testserver')
    replay.cookies.set(COOKIE_NAME, first)
    assert replay.get('/api/v1/me').status_code == 401


def test_administration_creates_the_first_household_and_user(account_db):
    settings, _ = account_db
    app = create_app(settings, clock=lambda: NOW)
    admin = TestClient(app, base_url='https://testserver', headers=ORIGIN)
    root = '/api/v1/admin'
    assert admin.get('/api/v1/users').json() == [] and admin.get(root + '/households').json() == []
    household = admin.post(root + '/households', json={'name': ' Testhaushalt ', 'timezone': 'Europe/Vienna'})
    assert household.status_code == 201 and household.json()['name'] == 'Testhaushalt'
    path = f'{root}/households/{household.json()["id"]}/members'
    assert admin.post(root + '/users', json={'login': ' Robin ', 'household_id': household.json()['id']}).json()['login'] == 'robin'
    assert admin.post(root + '/users', json={'login': 'anna'}).status_code == 201
    assert admin.post(path, json={'login': 'anna'}).status_code == 201
    listed = admin.get(root + '/households').json()
    assert [member['login'] for member in listed[0]['members']] == ['anna', 'robin']
    for body, status, code in [({'login': 'ROBIN'}, 409, 'LOGIN_EXISTS'), ({'login': '  '}, 422, 'INVALID_LOGIN'),
                               ({'login': 'new', 'household_id': str(uuid4())}, 404, 'NOT_FOUND')]:
        response = admin.post(root + '/users', json=body)
        assert (response.status_code, response.json()['error']['code']) == (status, code)
    # The rejected household assignment must not leave a half-created user behind.
    assert [user['login'] for user in admin.get('/api/v1/users').json()] == ['anna', 'robin']
    for body, code in [({'name': ' '}, 'INVALID_NAME'), ({'name': 'X', 'timezone': 'Not/AZone'}, 'INVALID_TIMEZONE')]:
        response = admin.post(root + '/households', json=body)
        assert (response.status_code, response.json()['error']['code']) == (422, code)
    assert admin.post(path, json={'login': 'anna'}).status_code == 409
    assert admin.post(path, json={'login': 'nobody'}).status_code == 404
    assert admin.post(f'{root}/households/{uuid4()}/members', json={'login': 'anna'}).status_code == 404
    assert admin.delete(path + '/' + str(uuid4())).status_code == 404
    for member in listed[0]['members']:
        assert admin.delete(path + '/' + member['membership_id']).status_code == 204
    assert admin.get(root + '/households').json()[0]['members'] == []


def test_administration_rejects_foreign_origins(account_db):
    settings, engine = account_db
    ids = seed(engine)
    api = TestClient(create_app(settings, clock=lambda: NOW), base_url='https://testserver')
    members = f'/api/v1/admin/households/{ids["x"]}/members'
    for headers in [{}, {'origin': 'https://foreign.invalid'}]:
        assert api.post('/api/v1/admin/users', json={'login': 'x'}, headers=headers).status_code == 403
        assert api.post('/api/v1/admin/households', json={'name': 'x'}, headers=headers).status_code == 403
        assert api.post(members, json={'login': 'synthetic-c'}, headers=headers).status_code == 403
        assert api.delete(members + '/' + str(ids['bx']), headers=headers).status_code == 403


def test_origin_csrf_expiry_disabled_and_cookie_flags(account_db):
    settings, engine = account_db
    seed(engine)
    time = [NOW]
    app = create_app(settings, clock=lambda: time[0])
    anonymous = TestClient(app, base_url='https://testserver')
    body = {'login': 'synthetic-a'}
    for headers in [{}, {'origin': 'https://foreign.invalid'}, {'origin': 'null'}]:
        assert anonymous.post('/api/v1/sessions', json=body, headers=headers).status_code == 403
    login = anonymous.post('/api/v1/sessions', json=body, headers=ORIGIN)
    cookie = login.headers['set-cookie'].lower()
    assert all(value in cookie for value in ['httponly', 'secure', 'samesite=lax', 'path=/'])
    for headers in [ORIGIN, {**ORIGIN, 'x-csrf-token': 'wrong'},
                    {'origin': 'https://foreign.invalid', 'x-csrf-token': login.json()['csrf_token']}]:
        assert anonymous.delete('/api/v1/sessions/current', headers=headers).status_code == 403
    assert anonymous.get('/api/v1/me').status_code == 200
    time[0] += timedelta(hours=settings.session_hours + 1)
    assert anonymous.get('/api/v1/me').status_code == 401
    time[0] = NOW
    a = client(app, 'a')
    with Session(engine) as db, db.begin():
        db.scalar(select(User).where(User.login_normalized == 'synthetic-a')).disabled_at = NOW
    assert a.get('/api/v1/me').status_code == 401
    assert anonymous.post('/api/v1/sessions', json=body, headers=ORIGIN).status_code == 404
    assert 'synthetic-a' not in [user['login'] for user in anonymous.get('/api/v1/users').json()]


def test_constraints_and_migration_on_populated_database(account_db):
    settings, engine = account_db
    ids = seed(engine)
    migrate(settings)
    assert set(inspect(engine).get_table_names()) == set(Base.metadata.tables) | {'alembic_version'}
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection,opts={'compare_server_default':True}), Base.metadata) == []
    with Session(engine) as db:
        assert db.get(Household, ids['x']).name == 'Testhaushalt X'
    for values in [dict(household_id=ids['x'], user_id=ids['a']), dict(household_id=uuid4(), user_id=ids['a'])]:
        with pytest.raises(IntegrityError), Session(engine) as db, db.begin():
            db.add(Membership(**values, joined_at=NOW, updated_at=NOW))
            db.flush()


def test_username_migration_keeps_accounts_and_reverses(account_db):
    settings, engine = account_db
    ids = seed(engine)
    migrate(settings, '0022', 'downgrade')
    with engine.connect() as connection:
        assert set(connection.scalars(text('SELECT role FROM memberships'))) == {'owner'}
        assert set(connection.scalars(text('SELECT password_hash FROM users'))) == {'!'}
    migrate(settings)
    with Session(engine) as db:
        assert db.get(User, ids['a']).login_normalized == 'synthetic-a'
        assert db.get(Membership, ids['bx']).household_id == ids['x']


@pytest.mark.parametrize('size', [1, 5])
def test_variable_household_sizes(account_db, size):
    settings, engine = account_db
    with Session(engine) as db, db.begin():
        for index in range(size):
            create_user(db, f'group-{index}', NOW)
        household = create_household(db, 'Variable Gruppe', 'group-0', 'Europe/Berlin', NOW)
        for index in range(1, size):
            add_member(db, household.id, f'group-{index}', NOW)
        household_id = household.id
    api = TestClient(create_app(settings, clock=lambda: NOW), base_url='https://testserver')
    assert api.post('/api/v1/sessions', json={'login':'group-0'}, headers=ORIGIN).status_code == 200
    assert len(api.get(f'/api/v1/households/{household_id}/members').json()) == size

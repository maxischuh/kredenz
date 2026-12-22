from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
import pytest

from app.main import create_app
from app.modules.accounts.models import User
from app.core.database import create_database_engine
from conftest import migrate
from test_accounts import seed, client, NOW, ORIGIN


def test_individual_language_across_devices_and_households(account_db):
    settings, engine = account_db
    ids = seed(engine)
    app = create_app(settings, clock=lambda: NOW)
    a, b = client(app, 'a'), client(app, 'b')
    assert a.get('/api/v1/me').json()['ui_language'] == 'en'
    assert b.patch('/api/v1/me', json={'ui_language':'de'}).json() == {'ui_language':'de'}
    assert client(app, 'a').get('/api/v1/me').json()['ui_language'] == 'en'
    assert b.get('/api/v1/me').json()['ui_language'] == 'de'
    for value in ['fr', '', None, 1, 'EN']:
        response = a.patch('/api/v1/me', json={'ui_language':value})
        assert response.status_code == 422
        assert response.json()['error']['code'] == 'INVALID_LANGUAGE'
        assert a.get('/api/v1/me').json()['ui_language'] == 'en'
    assert a.patch('/api/v1/me', json={'ui_language':'de', 'household_id':str(ids['x'])}).status_code == 422
    anonymous = TestClient(app, base_url='https://testserver')
    assert anonymous.patch('/api/v1/me', json={'ui_language':'en'}, headers=ORIGIN).status_code == 401
    assert a.patch('/api/v1/me', json={'ui_language':'de'}, headers={'x-csrf-token':'wrong'}).status_code == 403
    assert a.get('/api/v1/me').json()['ui_language'] == 'en'
    with pytest.raises(IntegrityError), Session(engine) as db, db.begin():
        db.get(User, ids['a']).ui_language = 'fr'
        db.flush()


def test_default_language_is_english_and_applies_to_new_users_only(account_db):
    settings, engine = account_db
    seed(engine)
    app = create_app(settings, clock=lambda: NOW)
    visitor = TestClient(app, base_url='https://testserver')
    assert visitor.get('/api/v1/settings').json() == {'default_language':'en'}
    assert visitor.put('/api/v1/admin/settings', json={'default_language':'de'}).status_code == 403
    for body in [{'default_language':'fr'}, {}, {'default_language':'de', 'other':1}]:
        assert visitor.put('/api/v1/admin/settings', json=body, headers=ORIGIN).status_code == 422
    assert visitor.put('/api/v1/admin/settings', json={'default_language':'de'}, headers=ORIGIN).json() == {'default_language':'de'}
    assert visitor.get('/api/v1/settings').json() == {'default_language':'de'}
    assert visitor.post('/api/v1/admin/users', json={'login':'synthetic-later'}, headers=ORIGIN).status_code == 201
    assert client(app, 'later').get('/api/v1/me').json()['ui_language'] == 'de'
    assert client(app, 'a').get('/api/v1/me').json()['ui_language'] == 'en'


def test_language_migration_backfills_existing_accounts(pg_settings):
    migrate(pg_settings, '0002')
    engine = create_database_engine(pg_settings)
    try:
        # Insert a synthetic pre-language user without accessing new ORM columns.
        from uuid import uuid4
        user_id = uuid4()
        with engine.begin() as connection:
            connection.execute(text('INSERT INTO users (id,login_normalized,password_hash,updated_at) VALUES (:id,:login,:hash,:now)'),
                               {'id':user_id,'login':'pre-language','hash':'synthetic-not-an-account-password','now':NOW})
        migrate(pg_settings)
        with engine.connect() as connection:
            assert connection.scalar(text('SELECT ui_language FROM users WHERE id=:id'), {'id':user_id}) == 'de'
            # An installation that already has users stays German until someone changes it.
            assert connection.scalar(text('SELECT default_language FROM installation')) == 'de'
    finally:
        engine.dispose()

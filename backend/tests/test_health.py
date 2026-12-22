from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.core.database import create_database_engine
from app.main import create_app


def test_liveness_does_not_connect_to_database():
    with patch('app.main.check_database') as check:
        with TestClient(create_app()) as client:
            response = client.get('/api/v1/health/live')
        assert response.status_code == 200
        assert response.json() == {'status': 'ok'}
        check.assert_not_called()


def test_readiness_recovers_without_restarting_api():
    failure = OperationalError('private query', {}, Exception('private connection'))
    with patch('app.main.check_database', side_effect=[None, failure, None]):
        with TestClient(create_app()) as client:
            assert client.get('/api/v1/health/ready').json() == {'status': 'ok'}
            unavailable = client.get('/api/v1/health/ready')
            assert unavailable.status_code == 503
            assert unavailable.json() == {'error': {
                'code': 'DATABASE_UNAVAILABLE', 'field': None, 'params': {},
                'message': 'The database is currently unavailable.',
            }}
            assert 'private' not in unavailable.text
            assert client.get('/api/v1/health/live').status_code == 200
            assert client.get('/api/v1/health/ready').status_code == 200


def test_database_uses_structured_credentials_and_timeouts():
    password = 'synthetic:@/ %#?'
    engine = create_database_engine(Settings(password=password))
    assert engine.url.password == password
    _, parameters = engine.dialect.create_connect_args(engine.url)
    assert parameters['password'] == password
    assert password not in repr(Settings(password=password))
    with patch('app.core.database.create_engine') as create:
        create_database_engine(Settings())
    assert create.call_args.kwargs['connect_args'] == {
        'connect_timeout': 2, 'options': '-c statement_timeout=2000',
    }

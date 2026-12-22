import os
from pathlib import Path
import socket
import subprocess
import sys
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.core.config import Settings
from app.core.database import create_database_engine


@pytest.fixture(scope='session')
def postgres_cluster(tmp_path_factory):
    binaries = os.environ.get('KREDENZ_TEST_POSTGRES_BIN')
    if not binaries:
        pytest.skip('Set KREDENZ_TEST_POSTGRES_BIN to PostgreSQL 16 binaries')
    path = tmp_path_factory.mktemp('account-postgres')
    binary = Path(binaries)
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1', 0))
        port = reservation.getsockname()[1]
    subprocess.run([str(binary/'initdb'), '-D', str(path/'db'), '-A', 'trust', '-U', 'mise', '--locale=C', '--encoding=UTF8'],
                   check=True, capture_output=True)
    control = [str(binary/'pg_ctl'), '-D', str(path/'db'), '-w']
    subprocess.run(control + ['start', '-l', str(path/'postgres.log'), '-o',
                              f'-h 127.0.0.1 -p {port} -c unix_socket_directories='], check=True, capture_output=True)
    try:
        yield port
    finally:
        subprocess.run(control + ['stop', '-m', 'fast'], check=True, capture_output=True)


@pytest.fixture
def pg_settings(postgres_cluster):
    settings = Settings(host='127.0.0.1', port=postgres_cluster, db='test_' + uuid4().hex,
                        user='mise', password='synthetic', KREDENZ_ALLOWED_ORIGINS=['https://testserver'])
    admin = create_database_engine(settings.model_copy(update={'db': 'postgres'}))
    try:
        with admin.connect().execution_options(isolation_level='AUTOCOMMIT') as connection:
            connection.execute(text(f'CREATE DATABASE "{settings.db}"'))
    finally:
        admin.dispose()
    return settings


def migrate(settings, revision='head', direction='upgrade'):
    environment = {'PATH': os.defpath, 'POSTGRES_HOST': settings.host, 'POSTGRES_PORT': str(settings.port),
                   'POSTGRES_USER': settings.user, 'POSTGRES_DB': settings.db, 'POSTGRES_PASSWORD': 'synthetic'}
    subprocess.run([sys.executable, '-m', 'alembic', direction, revision], env=environment,
                   check=True, capture_output=True, cwd=Path(__file__).resolve().parents[1])


@pytest.fixture
def account_db(pg_settings):
    migrate(pg_settings)
    engine = create_database_engine(pg_settings)
    try:
        yield pg_settings, engine
    finally:
        engine.dispose()

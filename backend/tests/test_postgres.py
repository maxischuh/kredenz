"""Opt-in test, always creating a fresh disposable PostgreSQL cluster."""
import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from app.core.config import Settings
from app.core.database import create_database_engine
from app.main import create_app


@pytest.mark.integration
def test_migration_database_outage_and_recovery(tmp_path):
    binary_directory = os.environ.get('KREDENZ_TEST_POSTGRES_BIN')
    if not binary_directory:
        pytest.skip('Set KREDENZ_TEST_POSTGRES_BIN to PostgreSQL 16 binaries')
    binaries = Path(binary_directory)
    cluster = tmp_path / 'pgdata'
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1', 0))
        port = reservation.getsockname()[1]

    def run(*arguments, **kwargs):
        try:
            return subprocess.run(arguments, check=True, capture_output=True, **kwargs)
        except subprocess.CalledProcessError as error:
            diagnostic = error.stderr.decode('utf-8', errors='replace').replace(str(tmp_path), '<test-directory>')
            pytest.fail('Disposable PostgreSQL command failed: '+diagnostic)

    run(str(binaries / 'initdb'), '-D', str(cluster), '-A', 'trust', '-U', 'mise',
        '--locale=C', '--encoding=UTF8')

    def control(action):
        arguments = [str(binaries / 'pg_ctl'), '-D', str(cluster), '-w', action]
        if action == 'start':
            arguments += ['-l', str(tmp_path / 'postgres.log'), '-o',
                          f'-h 127.0.0.1 -p {port} -c unix_socket_directories=']
        else:
            arguments += ['-m', 'fast']
        run(*arguments)

    control('start')
    settings = Settings(host='127.0.0.1', port=port, db='mise', user='mise', password='synthetic')
    try:
        admin = create_database_engine(settings.model_copy(update={'db': 'postgres'}))
        try:
            with admin.connect().execution_options(isolation_level='AUTOCOMMIT') as connection:
                connection.execute(text('CREATE DATABASE mise'))
        finally:
            admin.dispose()
        environment = {'PATH': os.defpath, 'POSTGRES_HOST': settings.host,
                       'POSTGRES_PORT': str(port), 'POSTGRES_DB': settings.db,
                       'POSTGRES_USER': settings.user, 'POSTGRES_PASSWORD': 'synthetic'}
        for _ in range(2):
            run(sys.executable, '-m', 'alembic', 'upgrade', 'head', env=environment,
                cwd=Path(__file__).resolve().parents[1])
        engine = create_database_engine(settings)
        try:
            with engine.connect() as connection:
                assert connection.scalar(text('SELECT version_num FROM alembic_version')) == '0025'
            from app.core.models import Base
            assert set(inspect(engine).get_table_names()) == set(Base.metadata.tables) | {'alembic_version'}
        finally:
            engine.dispose()
        with TestClient(create_app(settings)) as client:
            assert client.get('/api/v1/health/ready').status_code == 200
            control('stop')
            assert client.get('/api/v1/health/live').status_code == 200
            assert client.get('/api/v1/health/ready').status_code == 503
            control('start')
            assert client.get('/api/v1/health/ready').status_code == 200
    finally:
        control('stop')

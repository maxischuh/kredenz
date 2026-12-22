import threading
import time

from sqlalchemy import text

from app.core.database import create_database_engine
from conftest import migrate


def test_migrations_outlast_the_request_statement_timeout(pg_settings):
    """A slow disk stalls schema changes; a held lock stands in for it here."""
    migrate(pg_settings, '0001')
    engine = create_database_engine(pg_settings, statement_timeout_ms=0)
    try:
        with engine.connect() as blocker:
            blocker.execute(text('LOCK TABLE alembic_version IN ACCESS EXCLUSIVE MODE'))
            release = threading.Timer(4, blocker.rollback)
            started = time.monotonic()
            release.start()
            try:
                migrate(pg_settings)
            finally:
                release.join()
            assert time.monotonic() - started >= 4
        with engine.connect() as connection:
            assert connection.scalar(text('SELECT version_num FROM alembic_version')) == '0025'
    finally:
        engine.dispose()

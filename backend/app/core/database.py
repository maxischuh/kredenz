from fastapi import Request
from sqlalchemy import URL, create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import Session

from app.core.config import Settings


def create_database_engine(settings: Settings, *, connect_timeout: int = 2, statement_timeout_ms: int = 2000) -> Engine:
    # URL.create preserves special characters in passwords without interpolation.
    return create_engine(
        URL.create(
            "postgresql+psycopg",
            username=settings.user,
            password=settings.password.get_secret_value(),
            host=settings.host,
            port=settings.port,
            database=settings.db,
        ),
        connect_args={"connect_timeout": connect_timeout, "options": f"-c statement_timeout={statement_timeout_ms}"},
        poolclass=NullPool,
        hide_parameters=True,
    )


def check_database(engine: Engine) -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


def get_db(request: Request):
    with Session(request.app.state.database_engine) as session:
        commit_started = False
        try:
            with session.begin():
                yield session
                commit_started = True
            for path in session.info.get('obsolete_files', []):
                path.unlink(missing_ok=True)
        except BaseException as error:
            files = session.info.get('created_files', [])
            referenced = set()
            if files and commit_started:
                # A lost COMMIT acknowledgement must never delete committed media.
                if isinstance(error, DBAPIError) and error.connection_invalidated:
                    raise
                keys = [path.parent.name + '/' + path.name for path in files]
                try:
                    with request.app.state.database_engine.connect() as connection:
                        referenced = set(connection.scalars(text(
                            'SELECT raw_ref FROM recipe_versions WHERE raw_ref = ANY(:keys) '
                            'UNION ALL SELECT storage_key FROM media WHERE storage_key = ANY(:keys) '
                            'UNION ALL SELECT thumbnail_key FROM media WHERE thumbnail_key = ANY(:keys)'
                        ), {'keys':keys}))
                except SQLAlchemyError:
                    # Leave private unconfirmed objects for later review if status is unknown.
                    raise error
            for path in files:
                if path.parent.name + '/' + path.name not in referenced:
                    path.unlink(missing_ok=True)
            raise

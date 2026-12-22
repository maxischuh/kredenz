"""Local maintenance. Users and households are managed on the administration page."""
import argparse

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.database import create_database_engine
from app.modules.nutrition.bls import BLSFailure
from app.modules.nutrition.importer import import_bls


def main(argv=None):
    parser = argparse.ArgumentParser(description='Maintain Kredenz locally')
    commands = parser.add_subparsers(dest='command', required=True)
    bls_parser=commands.add_parser('import-bls',help='Import and activate a validated local BLS 4.0 dataset')
    bls_parser.add_argument('--data',required=True)
    bls_parser.add_argument('--components',required=True)
    bls_parser.add_argument('--version',default='4.0')
    args = parser.parse_args(argv)
    engine = create_database_engine(Settings())
    try:
        with Session(engine) as db, db.begin():
            result=import_bls(db,args.data,args.components,utc_now,args.version)
        print(f'BLS import complete: {result.created} created, {result.unchanged} unchanged; reactivated={result.reactivated}.')
    except BLSFailure as error:
        parser.exit(1,f'BLS import rejected: {error.code}.\n')
    except IntegrityError:
        parser.exit(1, 'The record already exists or violates a data constraint.\n')
    except SQLAlchemyError:
        parser.exit(1, 'The database is currently unavailable.\n')
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()

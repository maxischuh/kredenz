"""Disposable PostgreSQL-backed browser server. Never used by production startup."""
import os
import json
from decimal import Decimal
from pathlib import Path
import socket
import signal
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image
from sqlalchemy.orm import Session
import uvicorn

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.database import create_database_engine
from app.main import create_app
from io import BytesIO
from app.modules.imports.parser import ImportFailure
from app.modules.demo.service import recipe_file
from app.modules.imports.recipe_import import import_recipes
from app.modules.imports.service import import_file, import_limits
from app.modules.imports.web_fetch import Download
from app.modules.nutrition.models import FoodDataset,FoodEntry
from app.modules.accounts.models import Installation
from app.modules.accounts.service import create_user, create_household, add_member


def synthetic_web(url, *, image=False):
    """Stand in for the internet, so browser tests never leave this machine."""
    if image:
        photo = BytesIO()
        Image.new('RGB', (640, 480), '#94ae83').save(photo, 'PNG')
        return Download(url, 'image/png', photo.getvalue())
    if 'recipes.example/linsen' not in url:
        raise ImportFailure('RECIPE_NOT_FOUND')
    recipe = {'@type': 'Recipe', 'name': 'Linsen aus dem Netz', 'image': '/linsen.png', 'recipeYield': '30 Stück', 'totalTime': 'PT30M',
              'recipeIngredient': ['200 g rote Linsen'], 'recipeInstructions': [{'@type': 'HowToStep', 'text': 'Linsen garen.'}]}
    return Download('https://recipes.example/linsen', 'text/html', ('<script type="application/ld+json">' + json.dumps(recipe) + '</script>').encode())


def main():
    # Uvicorn restores and re-emits SIGTERM during shutdown. A default SIGTERM
    # handler would terminate Python before our finally block stops PostgreSQL.
    def terminate(_signal, _frame):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, terminate)
    binary = Path(os.environ['KREDENZ_TEST_POSTGRES_BIN'])
    with tempfile.TemporaryDirectory(prefix='kredenz-e2e-') as temporary:
        path = Path(temporary)
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        subprocess.run([str(binary/'initdb'), '-D', str(path/'db'), '-A', 'trust', '-U', 'mise', '--locale=C', '--encoding=UTF8'],
                       check=True, capture_output=True)
        control = [str(binary/'pg_ctl'), '-D', str(path/'db'), '-w']
        try:
            subprocess.run(control + ['start', '-l', str(path/'postgres.log'), '-o',
                                      f'-h 127.0.0.1 -p {port} -c unix_socket_directories='], check=True, capture_output=True)
            settings = Settings(host='127.0.0.1', port=port, db='postgres', user='mise', password='synthetic',
                                KREDENZ_DATA_DIR=path/'media', KREDENZ_COOKIE_SECURE=False, KREDENZ_ALLOWED_ORIGINS=['http://127.0.0.1:4174','http://127.0.0.1:4175','http://kredenz-home.test:4174',
                                # The iPhone app speaks to the server directly and names its address as the origin.
                                'http://127.0.0.1:8001'])
            environment = {'PATH': os.defpath, 'POSTGRES_HOST': settings.host, 'POSTGRES_PORT': str(port),
                           'POSTGRES_DB': settings.db, 'POSTGRES_USER': settings.user, 'POSTGRES_PASSWORD': 'synthetic'}
            subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                           cwd=Path(__file__).resolve().parents[1], env=environment, check=True, capture_output=True)
            engine = create_database_engine(settings)
            try:
                with Session(engine) as db, db.begin():
                    # Most browser flows cover the German catalog first and then switch to English.
                    db.get_one(Installation, 1).default_language = 'de'
                    dataset=FoodDataset(source='bls',version='synthetic-only',release='synthetic-test',digest='a'*64,components_digest='b'*64,active=True,
                        attribution='Synthetic browser dataset; these are not real BLS values.',license_url='https://creativecommons.org/licenses/by/4.0/',source_url='https://example.invalid/synthetic',modifications='Synthetic fixtures',updated_at=utc_now())
                    db.add(dataset);db.flush()
                    for code,name,kcal,protein in [('TEST-A','Alpha',150,10),('TEST-B','Beta',200,30)]:
                        db.add(FoodEntry(dataset_id=dataset.id,source_key=code,name_de='Testzutat '+name,name_en='Synthetic ingredient '+name,kcal=Decimal(kcal),protein_g=Decimal(protein),provenance={},updated_at=utc_now()))
                    for login in ['sync-de','sync-en','browser-owner','browser-member','browser-other','language-owner','language-other','library-de','library-en','web-de','web-en']:
                        create_user(db, login, utc_now())
                    create_household(db, 'Browserhaushalt X', 'browser-owner', 'Europe/Berlin', utc_now())
                    sync_household=create_household(db,'Synchronisierung Test','sync-de','Europe/Berlin',utc_now())
                    add_member(db,sync_household.id,'sync-en',utc_now())
                    for login in ['arrange-de','arrange-en']:
                        create_user(db,login,utc_now())
                        create_household(db,'Umplanen Test '+login[-2:],login,'Europe/Berlin',utc_now())
                    for login in ['steady-owner','steady-peer']:
                        create_user(db,login,utc_now())
                    steady_household=create_household(db,'Ruhige Liste Test','steady-owner','Europe/Berlin',utc_now())
                    add_member(db,steady_household.id,'steady-peer',utc_now())
                    second = create_household(db, 'Browserhaushalt Y', 'browser-other', 'Europe/Berlin', utc_now())
                    add_member(db, second.id, 'browser-owner', utc_now())
                    add_member(db, second.id, 'language-owner', utc_now())
                    add_member(db, second.id, 'language-other', utc_now())
                    for login in ['avatar-de','avatar-en-with-a-rather-long-username']:
                        avatar_user=create_user(db,login,utc_now())
                        avatar_household=create_household(db,'Avatar Test '+login[7:9],login,'Europe/Berlin',utc_now())
                        import_file(db,settings,avatar_household.id,avatar_user.id,BytesIO((Path(__file__).parents[2]/'tests/fixtures/example.melarecipe').read_bytes()),'fixture.melarecipe',utc_now)
                    for locale in ['de','en']:
                        create_user(db, 'offline-'+locale, utc_now())
                        create_household(db,'Offline Test '+locale,'offline-'+locale,'Europe/Berlin',utc_now())
                        create_household(db, 'Bibliothek Test '+locale, 'library-'+locale, 'Europe/Berlin', utc_now())
                        create_household(db, 'Webimport Test '+locale, 'web-'+locale, 'Europe/Berlin', utc_now())
                        owner=create_user(db, 'discover-'+locale, utc_now())
                        peer=create_user(db, 'discover-peer-'+locale, utc_now())
                        peer.ui_language='en'
                        household=create_household(db,'Abstimmung Test '+locale,owner.login_normalized,'Europe/Berlin',utc_now())
                        add_member(db,household.id,peer.login_normalized,utc_now())
                        fixture=(Path(__file__).parents[2]/'tests/fixtures/example.melarecipe').read_bytes()
                        import_file(db,settings,household.id,owner.id,BytesIO(fixture),'fixture.melarecipe',utc_now)
                        search_user=create_user(db,'search-'+locale,utc_now())
                        create_user(db,'search-peer-'+locale,utc_now())
                        search_household=create_household(db,'Suche Test '+locale,search_user.login_normalized,'Europe/Berlin',utc_now())
                        add_member(db,search_household.id,'search-peer-'+locale,utc_now())
                        import_recipes(db,settings,search_household.id,search_user.id,BytesIO(recipe_file(locale)),import_limits(settings),utc_now)
                        loading_user=create_user(db,'loading-'+locale,utc_now())
                        loading_household=create_household(db,'Loading Test '+locale,loading_user.login_normalized,'Europe/Berlin',utc_now())
                        import_file(db,settings,loading_household.id,loading_user.id,BytesIO(fixture),'fixture.melarecipe',utc_now)
                        flow_user=create_user(db,'flow-'+locale,utc_now())
                        create_household(db,'Wochenfluss Test '+locale,flow_user.login_normalized,'Europe/Berlin',utc_now())
                        lan_user=create_user(db,'lan-'+locale,utc_now())
                        lan_household=create_household(db,'Heimnetz Test '+locale,lan_user.login_normalized,'Europe/Berlin',utc_now())
                        import_file(db,settings,lan_household.id,lan_user.id,BytesIO(fixture),'fixture.melarecipe',utc_now)
                        week_owner=create_user(db, 'week-'+locale, utc_now())
                        week_peer=create_user(db, 'week-peer-'+locale, utc_now())
                        week_household=create_household(db,'Woche Test '+locale,week_owner.login_normalized,'Europe/Berlin',utc_now())
                        add_member(db,week_household.id,week_peer.login_normalized,utc_now())
                        import_file(db,settings,week_household.id,week_owner.id,BytesIO(fixture),'fixture.melarecipe',utc_now)
                        nutrition_owner=create_user(db, 'nutrition-'+locale, utc_now())
                        nutrition_household=create_household(db,'Nährwerte Test '+locale,nutrition_owner.login_normalized,'Europe/Berlin',utc_now())
                        nutrition_raw=json.loads(fixture);nutrition_raw.update(id='nutrition-recipe',title='Nährwert-Testgericht')
                        nutrition_raw['yield']='2 Portionen';nutrition_raw['ingredients']='200 g Testzutat Alpha\n100 g Testzutat Beta';nutrition_raw['instructions']='Zutaten mischen.'
                        import_file(db,settings,nutrition_household.id,nutrition_owner.id,BytesIO(json.dumps(nutrition_raw).encode()),'fixture.melarecipe',utc_now)
                        variant_owner=create_user(db, 'variants-'+locale, utc_now())
                        variant_household=create_household(db,'Varianten Test '+locale,variant_owner.login_normalized,'Europe/Berlin',utc_now())
                        for key,amount in [('Alpha',100),('Beta',200)]:
                            variant_raw=json.loads(fixture);variant_raw.update(id='variant-'+key,title='Varianten-'+key,ingredients=str(amount)+' g Testzutat')
                            variant_raw['yield']='1 Portion'
                            import_file(db,settings,variant_household.id,variant_owner.id,BytesIO(json.dumps(variant_raw).encode()),'fixture.melarecipe',utc_now)
                        cooking_owner=create_user(db, 'cooking-'+locale, utc_now())
                        cooking_household=create_household(db,'Kochen Test '+locale,cooking_owner.login_normalized,'Europe/Berlin',utc_now())
                        cooking_raw=json.loads(fixture);cooking_raw.update(id='cooking-recipe',title='Koch-Testgericht',ingredients='200 g Testnudeln\n1 Prise Testsalz',instructions='Zutaten mischen.')
                        cooking_raw['yield']='1 Portion'
                        import_file(db,settings,cooking_household.id,cooking_owner.id,BytesIO(json.dumps(cooking_raw).encode()),'fixture.melarecipe',utc_now)
                        everyday_owner=create_user(db, 'everyday-'+locale, utc_now())
                        everyday_peer=create_user(db, 'everyday-peer-'+locale, utc_now())
                        everyday_household=create_household(db,'Unterwegs Test '+locale,everyday_owner.login_normalized,'Europe/Berlin',utc_now())
                        add_member(db,everyday_household.id,everyday_peer.login_normalized,utc_now())
                        import_file(db,settings,everyday_household.id,everyday_owner.id,BytesIO(json.dumps({**cooking_raw,'id':'everyday-recipe','title':'Unterwegs-Testgericht'}).encode()),'fixture.melarecipe',utc_now)
                        shopping_owner=create_user(db, 'shopping-'+locale, utc_now())
                        shopping_household=create_household(db,'Einkauf Test '+locale,shopping_owner.login_normalized,'Europe/Berlin',utc_now())
                        for key,title,ingredients in [('peppers','Paprika-Testgericht','300 g Paprika\n200 g Paprika\n250 g Paprika\n100 g TK-Erbsen'),('sauce','Saucen-Testgericht','1000 g Testsauce')]:
                            shopping_raw=json.loads(fixture);shopping_raw.update(id='shopping-'+key,title=title,ingredients=ingredients,instructions='Nach der bestätigten Rezeptur zubereiten.')
                            shopping_raw['yield']='1 Portion'
                            import_file(db,settings,shopping_household.id,shopping_owner.id,BytesIO(json.dumps(shopping_raw).encode()),'fixture.melarecipe',utc_now)
            finally:
                engine.dispose()
            lifecycle_file = os.environ.get('KREDENZ_E2E_LIFECYCLE_FILE')
            if lifecycle_file:
                Path(lifecycle_file).write_text(json.dumps({'postgres_pid': int((path/'db/postmaster.pid').read_text().splitlines()[0]), 'directory': str(path)}))
            app = create_app(settings)
            app.state.fetch = synthetic_web
            uvicorn.run(app, host='127.0.0.1', port=int(os.environ.get('KREDENZ_E2E_API_PORT', '8001')))
        finally:
            if subprocess.run(control + ['status'], capture_output=True).returncode == 0:
                subprocess.run(control + ['stop', '-m', 'fast'], check=True, capture_output=True)


if __name__ == '__main__':
    main()

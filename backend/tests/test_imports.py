import base64
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from PIL import Image
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.storage import Storage
from app.main import create_app
from app.modules.imports.models import RecipeImport, ImportItem
from app.modules.recipes.models import Recipe, RecipeVersion, RecipeOverride, Media
from test_accounts import seed, client, NOW, ORIGIN
from test_import_parser import FIXTURE, archive


@pytest.fixture
def imports_api(account_db, tmp_path):
    settings, engine = account_db
    settings = settings.model_copy(update={'data_dir':tmp_path/'private-data'})
    ids = seed(engine)
    app = create_app(settings, clock=lambda: NOW)
    return settings, engine, ids, app, client(app,'a')


def upload(api, household_id, data, name='sample.melarecipe'):
    return api.post(f'/api/v1/households/{household_id}/imports', files={'file':(name,data,'application/octet-stream')})


def test_mixed_archive_idempotency_versions_and_tenant_isolation(imports_api):
    settings, engine, ids, app, a = imports_api
    assert a.patch('/api/v1/me',json={'ui_language':'en'}).status_code == 200
    original = FIXTURE.read_bytes()
    mixed = archive([('valid.melarecipe',original),('bad.melarecipe',b'{broken')]).getvalue()
    first = upload(a,ids['x'],mixed,'sample.melarecipes')
    assert first.status_code == 201, first.text
    assert {key:first.json()[key] for key in ['created','updated','unchanged','failed']} == {'created':1,'updated':0,'unchanged':0,'failed':1}
    again = upload(a,ids['x'],mixed,'sample.melarecipes')
    assert again.json()['unchanged'] == 1 and again.json()['failed'] == 1
    with Session(engine) as db:
        recipe = db.scalar(select(Recipe))
        stable_id = recipe.id
        assert db.get(RecipeVersion,recipe.current_version_id).servings == 4
    changed = json.loads(original); changed['title'] = 'Changed title'
    assert upload(a,ids['x'],json.dumps(changed)).json()['updated'] == 1
    with Session(engine) as db:
        assert db.scalar(select(Recipe)).id == stable_id
        assert db.scalar(select(func.count()).select_from(RecipeVersion)) == 2
    assert upload(a,ids['x'],original).json()['updated'] == 1
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(RecipeVersion)) == 2
        assert db.scalar(select(func.count()).select_from(ImportItem)) == 6
    assert upload(client(app,'b'),ids['x'],original).json()['unchanged'] == 1
    c = client(app,'c')
    assert upload(c,ids['x'],original).status_code == 404
    assert upload(c,ids['y'],original).json()['created'] == 1
    assert upload(TestClient(app),ids['x'],original).status_code == 401
    assert len(list(settings.data_dir.rglob('*.json'))) == 3


def test_global_archive_rejection_is_write_free(imports_api):
    settings, engine, ids, app, a = imports_api
    original = FIXTURE.read_bytes()
    # A valid first entry must not persist when a later entry violates a global rule.
    data = archive([('valid.melarecipe',original),('../escape.melarecipe',original)]).getvalue()
    response = upload(a,ids['x'],data,'unsafe.melarecipes')
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'UNSAFE_ARCHIVE'
    app.state.settings = settings.model_copy(update={'max_expanded_bytes':len(original)+1})
    data = archive([('one.melarecipe',original),('two.melarecipe',original)]).getvalue()
    limited = upload(a,ids['x'],data,'large.melarecipes')
    assert limited.status_code == 413
    assert limited.json()['error']['params']['limit'] == 'expanded_bytes'
    with Session(engine) as db:
        for model in [RecipeImport,ImportItem,Recipe,RecipeVersion,Media]:
            assert db.scalar(select(func.count()).select_from(model)) == 0
    assert not settings.data_dir.exists()


def test_limits_file_types_csrf_and_multipart_cleanup(imports_api):
    settings, engine, ids, app, a = imports_api
    assert upload(a,ids['x'],b'{}','unsupported.zip').status_code == 415
    assert a.post(f'/api/v1/households/{ids["x"]}/imports',json={}).status_code == 415
    assert a.post(f'/api/v1/households/{ids["x"]}/imports',files={'other':('sample.melarecipe',b'{}')}).status_code == 422
    assert a.post(f'/api/v1/households/{ids["x"]}/imports', files={'file':('sample.melarecipe',FIXTURE.read_bytes())},headers={'x-csrf-token':'wrong'}).status_code == 403
    app.state.settings = settings.model_copy(update={'max_upload_bytes':10})
    assert upload(a,ids['x'],FIXTURE.read_bytes()).status_code == 413
    app.state.settings = settings.model_copy(update={'max_entry_bytes':10})
    assert upload(a,ids['x'],FIXTURE.read_bytes()).status_code == 413
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(RecipeImport)) == 0


def test_preserves_overrides_and_marks_changed_source_for_review(imports_api):
    settings, engine, ids, app, a = imports_api
    original = FIXTURE.read_bytes()
    assert upload(a,ids['x'],original).json()['created'] == 1
    with Session(engine) as db, db.begin():
        recipe = db.scalar(select(Recipe))
        db.add(RecipeOverride(household_id=ids['x'], recipe_id=recipe.id, field='servings', value_json='6',
                              based_on_version_id=recipe.current_version_id,needs_review=False,updated_at=NOW))
    changed = json.loads(original); changed['yield'] = '8 Portionen'
    assert upload(a,ids['x'],json.dumps(changed)).json()['updated'] == 1
    with Session(engine) as db:
        override = db.scalar(select(RecipeOverride))
        assert override.value_json == '6'
        assert override.needs_review is True


def test_private_images_are_sanitized_and_oversize_is_global(imports_api):
    settings, engine, ids, app, a = imports_api
    image = Image.new('RGB',(16,16),'red'); raw = BytesIO()
    exif = Image.Exif(); exif[0x010E] = 'synthetic private metadata'
    image.save(raw,format='JPEG',exif=exif)
    recipe = json.loads(FIXTURE.read_bytes()); recipe['images'] = [base64.b64encode(raw.getvalue()).decode(),'invalid image']
    result = upload(a,ids['x'],json.dumps(recipe))
    assert result.status_code == 201
    assert result.json()['created'] == 1 and result.json()['warnings'] == 1
    storage = Storage(settings.data_dir)
    with Session(engine) as db:
        media = db.scalar(select(Media))
        assert media.mime == 'image/jpeg'
        with Image.open(storage.path(media.storage_key)) as display:
            assert not display.getexif()
        assert 'synthetic private metadata' not in storage.path(media.storage_key).read_bytes().decode('latin1')
    app.state.settings = settings.model_copy(update={'max_image_pixels':10})
    oversized = upload(a,ids['x'],json.dumps(recipe))
    assert oversized.status_code == 413
    assert oversized.json()['error']['params']['limit'] == 'image_pixels'
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(RecipeImport)) == 1


def test_file_failure_cleans_new_objects_and_rolls_back_recipe(imports_api):
    settings, engine, ids, app, a = imports_api
    actual_write = Storage.write
    def fail_after_write(self,category,suffix,data,db):
        actual_write(self,category,suffix,data,db)
        raise OSError('synthetic storage failure')
    with patch('app.core.storage.Storage.write',fail_after_write):
        report = upload(a,ids['x'],FIXTURE.read_bytes())
    assert report.status_code == 201
    assert report.json()['failed'] == 1
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Recipe)) == 0
        assert db.scalar(select(func.count()).select_from(RecipeVersion)) == 0
    assert not list(settings.data_dir.rglob('*.json'))


def test_database_rejects_cross_household_current_version(imports_api):
    settings, engine, ids, app, a = imports_api
    upload(a,ids['x'],FIXTURE.read_bytes())
    upload(client(app,'c'),ids['y'],FIXTURE.read_bytes())
    with Session(engine) as db:
        x = db.scalar(select(Recipe).where(Recipe.household_id == ids['x']))
        y = db.scalar(select(Recipe).where(Recipe.household_id == ids['y']))
        x_id, foreign_version = x.id, y.current_version_id
    with pytest.raises(IntegrityError), Session(engine) as db, db.begin():
        db.get(Recipe,x_id).current_version_id = foreign_version
        db.flush()
    unrelated = json.loads(FIXTURE.read_bytes()); unrelated['id'] = 'another-recipe'
    assert upload(a,ids['x'],json.dumps(unrelated)).json()['created'] == 1
    with Session(engine) as db:
        other = db.scalar(select(Recipe).where(Recipe.household_id == ids['x'],Recipe.source_key == 'another-recipe'))
        other_version = other.current_version_id
    with pytest.raises(IntegrityError), Session(engine) as db, db.begin():
        db.get(Recipe,x_id).current_version_id = other_version
        db.flush()


def test_ordinary_json_body_limits_without_reflecting_input():
    api = TestClient(create_app())
    response = api.post('/api/v1/sessions', content=b'x'*(1024*1024+1),headers={'content-type':'application/json'})
    assert response.status_code == 413
    assert response.json()['error']['code'] == 'REQUEST_LIMIT'


def test_outer_transaction_failure_removes_files_and_never_reports_success(imports_api):
    settings, engine, ids, app, a = imports_api
    from sqlalchemy.orm import SessionTransaction
    from sqlalchemy.exc import OperationalError
    commit = SessionTransaction.commit
    def reject_commit(transaction, *args, **kwargs):
        if transaction.parent is None and transaction.session.info.get('created_files'):
            raise OperationalError('synthetic commit failure', {}, Exception('synthetic'))
        return commit(transaction, *args, **kwargs)
    with patch.object(SessionTransaction,'commit',reject_commit):
        response = upload(a,ids['x'],FIXTURE.read_bytes())
    assert response.status_code == 503
    assert not list(settings.data_dir.rglob('*.json'))
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(RecipeImport)) == 0
        assert db.scalar(select(func.count()).select_from(Recipe)) == 0


def test_truncated_raster_keeps_recipe_with_warning(imports_api):
    settings, engine, ids, app, a = imports_api
    image = Image.new('RGB',(128,128),'red'); raw = BytesIO(); image.save(raw,format='JPEG')
    recipe = json.loads(FIXTURE.read_bytes())
    recipe['images'] = [base64.b64encode(raw.getvalue()[:-20]).decode()]
    result = upload(a,ids['x'],json.dumps(recipe))
    assert result.status_code == 201
    assert result.json()['created'] == 1 and result.json()['warnings'] == 1
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Media)) == 0


def test_database_import_and_override_boundaries(imports_api):
    settings, engine, ids, app, a = imports_api
    upload(a,ids['x'],FIXTURE.read_bytes())
    upload(client(app,'c'),ids['y'],FIXTURE.read_bytes())
    with Session(engine) as db:
        x = db.scalar(select(Recipe).where(Recipe.household_id==ids['x']))
        y = db.scalar(select(Recipe).where(Recipe.household_id==ids['y']))
        imported = db.scalar(select(RecipeImport).where(RecipeImport.household_id==ids['x']))
        x_id, y_version, import_id = x.id, y.current_version_id, imported.id
    invalid = [
        ImportItem(household_id=ids['y'],import_id=import_id,entry_index=100,result='failed',warnings=[],updated_at=NOW),
        RecipeOverride(household_id=ids['x'],recipe_id=x_id,field='servings',value_json='2',based_on_version_id=y_version,needs_review=False,updated_at=NOW),
        Media(household_id=ids['x'],version_id=y_version,position=0,mime='image/png',storage_key='synthetic',thumbnail_key='synthetic',byte_size=1,updated_at=NOW),
        Recipe(household_id=ids['x'],source='mela',source_key='synthetic-001',updated_at=NOW),
    ]
    for value in invalid:
        with pytest.raises(IntegrityError), Session(engine) as db, db.begin():
            db.add(value); db.flush()


def test_uncertain_commit_acknowledgement_keeps_committed_originals(imports_api):
    settings, engine, ids, app, a = imports_api
    from sqlalchemy.orm import SessionTransaction
    from sqlalchemy.exc import OperationalError
    commit = SessionTransaction.commit
    def lose_acknowledgement(transaction,*args,**kwargs):
        uncertain = transaction.parent is None and bool(transaction.session.info.get('created_files'))
        result = commit(transaction,*args,**kwargs)
        if uncertain:
            raise OperationalError('synthetic lost acknowledgement',{},Exception('synthetic'),connection_invalidated=True)
        return result
    with patch.object(SessionTransaction,'commit',lose_acknowledgement):
        response = upload(a,ids['x'],FIXTURE.read_bytes())
    assert response.status_code == 503
    with Session(engine) as db:
        version = db.scalar(select(RecipeVersion))
        assert Storage(settings.data_dir).path(version.raw_ref).is_file()
    # Retry safely discovers the already committed recipe instead of duplicating it.
    assert upload(a,ids['x'],FIXTURE.read_bytes()).json()['unchanged'] == 1


def test_unsupported_image_formats_never_start_external_decoders():
    from app.modules.imports.images import validate_images
    from app.modules.imports.parser import parse_recipe
    image = Image.new('RGB',(16,16),'red'); raw = BytesIO(); image.save(raw,format='EPS')
    recipe = json.loads(FIXTURE.read_bytes()); recipe['images'] = [base64.b64encode(raw.getvalue()).decode()]
    with patch('PIL.EpsImagePlugin.Ghostscript') as external:
        assert validate_images(parse_recipe(json.dumps(recipe).encode()),20_000_000) == ['INVALID_IMAGE']
    external.assert_not_called()

from sqlalchemy import select,func
from sqlalchemy.orm import Session
from app.modules.nutrition.importer import import_bls
from app.modules.nutrition.models import FoodDataset,FoodEntry,RecipeIngredient
from test_bls import workbooks
from test_imports import imports_api,upload
from test_import_parser import FIXTURE
from test_accounts import NOW


def test_local_bls_import_is_atomic_idempotent_and_preserves_known_versions(account_db,tmp_path):
    _,engine=account_db
    first=workbooks(tmp_path,value='1.23456')
    with Session(engine) as db,db.begin():
        assert import_bls(db,*first,lambda:NOW).created==1
    with Session(engine) as db,db.begin():
        assert import_bls(db,*first,lambda:NOW).unchanged==1
    original_data=first[0].read_bytes();original_components=first[1].read_bytes()
    changed=workbooks(tmp_path,value='<LOD')
    with Session(engine) as db,db.begin():
        assert import_bls(db,*changed,lambda:NOW).created==1
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(FoodDataset))==2
        assert db.scalar(select(func.count()).select_from(FoodEntry))==2
        active=db.scalar(select(FoodDataset).where(FoodDataset.active.is_(True)))
        entry=db.scalar(select(FoodEntry).where(FoodEntry.dataset_id==active.id))
        assert entry.protein_g is None and entry.provenance['protein_g']['qualifier']=='<LOD'
    first[0].write_bytes(original_data);first[1].write_bytes(original_components)
    with Session(engine) as db,db.begin():
        assert import_bls(db,*first,lambda:NOW).reactivated is True
    with Session(engine) as db:
        assert len(db.scalars(select(FoodDataset).where(FoodDataset.active.is_(True))).all())==1


def test_imported_recipe_lines_are_unconfirmed_and_source_language_is_preserved(imports_api):
    _,engine,ids,_,a=imports_api
    assert upload(a,ids['x'],FIXTURE.read_bytes()).json()['created']==1
    with Session(engine) as db:
        rows=db.scalars(select(RecipeIngredient).where(RecipeIngredient.household_id==ids['x']).order_by(RecipeIngredient.position)).all()
        assert [row.raw_line for row in rows]==['200 g rote Linsen','600 ml Wasser']
        assert all(not row.confirmed and row.profile_id is None and row.edible_g is None for row in rows)
    assert upload(a,ids['x'],FIXTURE.read_bytes()).json()['unchanged']==1
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(RecipeIngredient))==2


def test_migration_backfills_existing_source_lines_without_confirming_them(pg_settings):
    from conftest import migrate
    from test_accounts import seed_before_username_links
    from app.core.database import create_database_engine
    from app.modules.recipes.models import Recipe,RecipeVersion
    migrate(pg_settings,'0007')
    engine=create_database_engine(pg_settings)
    try:
        ids=seed_before_username_links(engine)
        with Session(engine) as db,db.begin():
            record=Recipe(household_id=ids['x'],source='mela',source_key='synthetic-migration',updated_at=NOW)
            db.add(record);db.flush()
            version=RecipeVersion(household_id=ids['x'],recipe_id=record.id,digest='a'*64,raw_ref='originals/synthetic.json',title='Synthetic migration',servings=2,
                ingredients_raw='# Sauce\r\n200 g Testzutat\r\n\r\n600 ml Wasser',updated_at=NOW)
            db.add(version);db.flush();record.current_version_id=version.id
        migrate(pg_settings)
        with Session(engine) as db:
            rows=db.scalars(select(RecipeIngredient).where(RecipeIngredient.household_id==ids['x']).order_by(RecipeIngredient.position)).all()
            assert [row.raw_line for row in rows]==['200 g Testzutat','600 ml Wasser']
            assert all(not row.confirmed and row.profile_id is None and row.edible_g is None for row in rows)
    finally:engine.dispose()

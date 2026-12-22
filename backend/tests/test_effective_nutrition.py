import json
from decimal import Decimal as D
from sqlalchemy import event,select
from sqlalchemy.orm import Session
from app.modules.recipes.models import Recipe,RecipeVersion
from app.modules.nutrition.models import Ingredient,NutrientProfile,RecipeIngredient,RecipeNutritionPreference,NutritionSettings
from test_imports import imports_api,upload
from test_import_parser import FIXTURE
from test_accounts import NOW


def mapped_recipe(imports_api,mela=None):
    _,engine,ids,_,a=imports_api
    raw=json.loads(FIXTURE.read_bytes());raw['yield']='2 Portionen'
    if mela is not None:raw['nutrition']=mela
    upload(a,ids['x'],json.dumps(raw))
    with Session(engine) as db,db.begin():
        recipe=db.scalar(select(Recipe).where(Recipe.household_id==ids['x']))
        lines=db.scalars(select(RecipeIngredient).where(RecipeIngredient.recipe_version_id==recipe.current_version_id).order_by(RecipeIngredient.position)).all()
        for index,(line,kcal,protein,grams) in enumerate(zip(lines,[150,200],[10,30],[200,100])):
            ingredient=Ingredient(household_id=ids['x'],identity_key='synthetic-'+str(index),canonical_name='Synthetic food '+str(index),state='raw',updated_at=NOW)
            db.add(ingredient);db.flush()
            profile=NutrientProfile(household_id=ids['x'],ingredient_id=ingredient.id,source='custom',source_version='synthetic-v1',source_label='Synthetic confirmed label',basis_g=D(100),kcal=D(kcal),protein_g=D(protein),confirmed=True,updated_at=NOW)
            db.add(profile);db.flush();ingredient.current_profile_id=profile.id
            line.ingredient_id=ingredient.id;line.profile_id=profile.id;line.edible_g=D(grams);line.confirmed=True;line.revision+=1
        recipe_id=recipe.id
    return f'/api/v1/households/{ids["x"]}/recipes/{recipe_id}',recipe_id


def test_card_and_detail_use_complete_metric_coverage_without_guessing_fibre(imports_api):
    _,engine,ids,_,a=imports_api
    path,recipe_id=mapped_recipe(imports_api)
    detail=a.get(path).json()['nutrition']
    card=a.get(path.rsplit('/',1)[0]).json()['items'][0]['nutrition']
    assert detail==card
    assert detail['kcal']=='250' and detail['protein_g']=='25'
    assert detail['fibre_g'] is None
    assert detail['protein_score_display']=='1.00' and detail['protein_band']=='very_high'
    assert detail['coverage']['protein_g']['known_inputs']==2
    assert detail['coverage']['protein_g']['complete'] is True
    assert detail['coverage']['fibre_g']['complete'] is False
    assert detail['metric_sources']['protein_g']['source']=='calculated'
    with Session(engine) as db,db.begin():
        row=db.scalar(select(RecipeIngredient).where(RecipeIngredient.household_id==ids['x']).order_by(RecipeIngredient.position))
        row.confirmed=False;row.revision+=1
    updated=a.get(path).json()['nutrition']
    assert updated['protein_g'] is None and updated['protein_score'] is None


def test_metric_source_conflicts_require_explicit_resolution(imports_api):
    _,engine,ids,_,a=imports_api
    path,recipe_id=mapped_recipe(imports_api,'Pro Portion: 250 kcal, 20 g Protein')
    unresolved=a.get(path).json()['nutrition']
    assert unresolved['protein_g']=='20' and unresolved['status']=='needs_review'
    assert unresolved['protein_score'] is None
    with Session(engine) as db,db.begin():
        db.add(RecipeNutritionPreference(household_id=ids['x'],recipe_id=recipe_id,source_choices={'protein_g':'calculated'},updated_at=NOW))
    resolved=a.get(path).json()['nutrition']
    assert resolved['protein_g']=='25' and resolved['kcal']=='250'
    assert resolved['source']=='mixed' and resolved['protein_score_display']=='1.00'
    assert resolved['metric_sources']['kcal']['source']=='mela'
    assert resolved['metric_sources']['protein_g']['source']=='calculated'
    assert resolved['status']=='partial'


def test_configurable_tags_and_unrounded_thresholds_do_not_change_absolute_values(imports_api):
    _,engine,ids,_,a=imports_api
    path,_=mapped_recipe(imports_api)
    with Session(engine) as db,db.begin():
        db.add(NutritionSettings(household_id=ids['x'],protein_thresholds=['0.5','0.65','1.1','1.2'],fibre_thresholds=['1','1.5','2'],protein_tags=False,fibre_tags=False,updated_at=NOW))
    values=a.get(path).json()['nutrition']
    assert values['protein_g']=='25' and values['protein_score']=='1'
    assert values['protein_band']=='good' and values['protein_tags_enabled'] is False


def test_effective_view_never_combines_original_and_corrected_serving_bases(imports_api):
    _,engine,ids,_,a=imports_api
    path,recipe_id=mapped_recipe(imports_api,'Pro Portion: 580 kcal')
    with Session(engine) as db,db.begin():
        for profile in db.scalars(select(NutrientProfile).where(NutrientProfile.household_id==ids['x'])):profile.kcal=None
    card=a.get(path).json()
    assert a.patch(path,json={'expected_revision':card['revision'],'overrides':{'servings':'4'}}).status_code==200
    current=a.get(path).json()['nutrition']
    assert current['protein_g']=='12.5'
    assert current['kcal'] is None and current['protein_score'] is None
    assert current['basis']=='serving'


def test_private_profile_references_and_negative_values_are_database_guarded(imports_api):
    import pytest
    from sqlalchemy.exc import IntegrityError
    from app.modules.nutrition.models import IngredientAlias
    _,engine,ids,_,_=imports_api
    mapped_recipe(imports_api)
    with Session(engine) as db:
        lines=db.scalars(select(RecipeIngredient).where(RecipeIngredient.household_id==ids['x']).order_by(RecipeIngredient.position)).all()
        first_id,first_ingredient=lines[0].id,lines[0].ingredient_id
        second_profile=lines[1].profile_id
    for action in ('mapping-profile','ingredient-profile','negative','foreign-alias'):
        with pytest.raises(IntegrityError),Session(engine) as db,db.begin():
            if action=='mapping-profile':db.get(RecipeIngredient,first_id).profile_id=second_profile
            elif action=='ingredient-profile':db.get(Ingredient,first_ingredient).current_profile_id=second_profile
            elif action=='negative':db.get(NutrientProfile,second_profile).protein_g=D(-1)
            else:db.add(IngredientAlias(household_id=ids['y'],ingredient_id=first_ingredient,alias='Synthetic alias',alias_key='synthetic alias',language='und',state='raw',updated_at=NOW))
            db.flush()


def test_recipe_page_uses_a_fixed_number_of_queries_and_matches_single_details(imports_api):
    _,engine,ids,app,a=imports_api
    path,_=mapped_recipe(imports_api,'Pro Portion: 250 kcal, 20 g Protein')
    listing=path.rsplit('/',1)[0]
    statements=[]
    def count():
        statements.clear()
        response=a.get(listing,params={'limit':100});assert response.status_code==200
        return len(statements),response.json()['items']
    target=app.state.database_engine
    event.listen(target,'before_cursor_execute',lambda *arguments:statements.append(arguments[2]))
    single,items=count();assert len(items)==1
    raw=json.loads(FIXTURE.read_bytes())
    for index in range(4):
        raw.update(id=f'page-{index}',title=f'Page {index}');raw['yield']=f'{index+1} Portionen'
        assert upload(a,ids['x'],json.dumps(raw)).json()['created']==1
    changed=a.get(listing).json()['items'][1]
    assert a.patch(listing+'/'+changed['id'],json={'expected_revision':changed['revision'],'overrides':{'servings':'7'}}).status_code==200
    with Session(engine) as db,db.begin():
        # A choice made for the current version, so the conflict and preference paths are both on the page.
        mapped=db.scalar(select(Recipe).where(Recipe.id==path.rsplit('/',1)[1]))
        db.add(RecipeNutritionPreference(household_id=ids['x'],recipe_id=mapped.id,based_on_version_id=mapped.current_version_id,source_choices={'protein_g':'calculated'},manual_tags=['guilty_pleasure'],updated_at=NOW))
    several,items=count();assert len(items)==5
    assert several==single
    for item in items:
        detail=a.get(listing+'/'+item['id']).json()
        assert {key:detail[key] for key in item}==item
    assert {item['servings'] for item in items}>={'2','7'}

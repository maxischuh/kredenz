import base64,json
from decimal import Decimal
from uuid import UUID,uuid4
from sqlalchemy import select,or_
from app.core.errors import fail
from app.modules.recipes.models import Recipe,RecipeVersion
from app.modules.recipes.nutrition import decimal_string
from app.modules.nutrition.calculations import METRICS
from app.modules.nutrition.effective import recipe_nutrition,recipe_parts,settings_view
from app.modules.nutrition.ingredients import alias_key,mass_suggestion
from app.modules.nutrition.models import FoodDataset,FoodEntry,Ingredient,IngredientAlias,NutrientProfile,RecipeIngredient,RecipeNutritionPreference,NutritionTarget,NutritionSettings
from app.modules.nutrition.schemas import SourceDatasetView,FoodView,FoodSearch,IngredientView,IngredientLineView,RecipeNutrition,TargetView


def recipe(db,household_id,recipe_id):
    row=db.scalar(select(Recipe).where(Recipe.household_id==household_id,Recipe.id==recipe_id,Recipe.archived_at.is_(None)))
    if row is None:fail(404,'NOT_FOUND','The recipe was not found.')
    return row


def dataset_view(row):return SourceDatasetView.model_validate(row,from_attributes=True)


def food_view(db,row):
    return FoodView(id=row.id,source_key=row.source_key,name_de=row.name_de,name_en=row.name_en,
        values={metric:decimal_string(getattr(row,metric)) for metric in METRICS},provenance=row.provenance,dataset=dataset_view(db.get(FoodDataset,row.dataset_id)))


def get_food(db,food_id):
    row=db.get(FoodEntry,food_id)
    if row is None:fail(404,'NOT_FOUND','The public food profile was not found.')
    return food_view(db,row)


def search_foods(db,query,cursor,limit):
    dataset=db.scalar(select(FoodDataset).where(FoodDataset.source=='bls',FoodDataset.active.is_(True)))
    if dataset is None:return FoodSearch(items=[],next_cursor=None)
    escaped=query.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
    statement=select(FoodEntry).where(FoodEntry.dataset_id==dataset.id,or_(FoodEntry.name_de.ilike('%'+escaped+'%',escape='\\'),FoodEntry.name_en.ilike('%'+escaped+'%',escape='\\'),FoodEntry.source_key.ilike('%'+escaped+'%',escape='\\')))
    if cursor:
        try:
            value=json.loads(base64.b64decode(cursor+'='*(-len(cursor)%4),altchars=b'-_',validate=True))
            if not isinstance(value,list) or len(value)!=3 or value[0]!=str(dataset.id) or value[1]!=query or not isinstance(value[2],str):raise ValueError('Cursor changed source')
            statement=statement.where(FoodEntry.source_key>value[2])
        except (ValueError,TypeError,UnicodeError,RecursionError):fail(422,'INVALID_CURSOR','The food cursor is invalid.')
    rows=db.scalars(statement.order_by(FoodEntry.source_key).limit(limit+1)).all()
    following=base64.urlsafe_b64encode(json.dumps([str(dataset.id),query,rows[limit-1].source_key]).encode()).decode().rstrip('=') if len(rows)>limit else None
    return FoodSearch(items=[food_view(db,row) for row in rows[:limit]],next_cursor=following)


def ingredient_view(db,row):
    profile=db.get(NutrientProfile,row.current_profile_id) if row.current_profile_id else None
    return IngredientView(id=row.id,revision=row.revision,canonical_name=row.canonical_name,state=row.state,default_unit=row.default_unit,category=row.category,
        profile_id=profile.id if profile else None,source_label=profile.source_label if profile else None,
        source_version=profile.source_version if profile else None,source=profile.source if profile else None,basis_g=decimal_string(profile.basis_g) if profile else None,
        values={metric:decimal_string(getattr(profile,metric)) if profile else None for metric in METRICS})


def search_ingredients(db,household_id,query):
    escaped=query.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
    rows=db.scalars(select(Ingredient).where(Ingredient.household_id==household_id,Ingredient.canonical_name.ilike('%'+escaped+'%',escape='\\')).order_by(Ingredient.canonical_name,Ingredient.id).limit(100)).all()
    return [ingredient_view(db,row) for row in rows]


def nutrition_view(db,household_id,recipe_id):
    record=recipe(db,household_id,recipe_id);version=db.get(RecipeVersion,record.current_version_id)
    _,amount,_,lines,profiles,preference=recipe_parts(db,record,version)
    effective,mela,derived,conflicts=recipe_nutrition(db,record,version)
    items=[];dataset_ids=set()
    for line in lines:
        ingredient=db.get(Ingredient,line.ingredient_id) if line.ingredient_id else None
        profile=profiles.get(line.profile_id)
        candidates=[]
        # Exact aliases are suggestions only; never confirm a mapping from language or text similarity.
        keys={alias_key(line.raw_line)}
        import re
        noun=re.sub(r'^\s*\d+(?:[.,]\d+)?\s*(?:kg|g|ml|l)\b\s*','',line.raw_line,flags=re.I)
        keys.add(alias_key(noun))
        aliases=db.scalars(select(IngredientAlias).where(IngredientAlias.household_id==household_id,IngredientAlias.alias_key.in_(keys))).all()
        for candidate in sorted({alias.ingredient_id for alias in aliases}):candidates.append(ingredient_view(db,db.get(Ingredient,candidate)))
        if profile and profile.food_entry_id:dataset_ids.add(db.get(FoodEntry,profile.food_entry_id).dataset_id)
        items.append(IngredientLineView(id=line.id,revision=line.revision,position=line.position,raw_line=line.raw_line,
            ingredient_id=line.ingredient_id,profile_id=line.profile_id,food_entry_id=profile.food_entry_id if profile else None,
            profile_source=profile.source if profile else None,profile_basis_g=decimal_string(profile.basis_g) if profile else None,
            profile_values={metric:decimal_string(getattr(profile,metric)) if profile else None for metric in METRICS},
            ingredient_name=ingredient.canonical_name if ingredient else None,state=ingredient.state if ingredient else 'unknown',
            edible_g=decimal_string(line.edible_g),purchase_qty=decimal_string(line.purchase_qty),purchase_unit=line.purchase_unit,confirmed=line.confirmed,
            suggested_edible_g=decimal_string(mass_suggestion(line.raw_line)),source_label=profile.source_label if profile else None,source_version=profile.source_version if profile else None,candidates=candidates))
    return RecipeNutrition(recipe_id=record.id,recipe_version_id=version.id,revision=record.revision,servings=decimal_string(amount),effective=effective,mela=mela,calculated=derived,
        source_choices=preference.source_choices if preference else {},manual_tags=preference.manual_tags if preference else [],conflicts=conflicts,ingredients=items,
        attribution=[dataset_view(db.get(FoodDataset,dataset_id)) for dataset_id in sorted(dataset_ids)])


def add_alias(db,ingredient,alias,language,now):
    key=alias_key(alias)
    known=db.scalar(select(IngredientAlias).where(IngredientAlias.household_id==ingredient.household_id,IngredientAlias.ingredient_id==ingredient.id,
        IngredientAlias.alias_key==key,IngredientAlias.language==language,IngredientAlias.state==ingredient.state))
    if known is None:db.add(IngredientAlias(household_id=ingredient.household_id,ingredient_id=ingredient.id,alias=alias,alias_key=key,language=language,state=ingredient.state,updated_at=now))


def map_line(db,household_id,line_id,body,now):
    line=db.scalar(select(RecipeIngredient).where(RecipeIngredient.household_id==household_id,RecipeIngredient.id==line_id))
    if line is None:fail(404,'NOT_FOUND','The ingredient line was not found.')
    if line.revision!=body.expected_revision:fail(409,'STALE_REVISION','Reload the ingredient before changing its mapping.')
    version=db.get(RecipeVersion,line.recipe_version_id)
    record=recipe(db,household_id,version.recipe_id)
    if record.current_version_id!=line.recipe_version_id:fail(409,'SOURCE_VERSION_CHANGED','Reload the current source version before correcting ingredients.')
    ingredient=None;profile=None;created_ingredient=False
    if body.ingredient_id:
        ingredient=db.scalar(select(Ingredient).where(Ingredient.household_id==household_id,Ingredient.id==body.ingredient_id))
        if ingredient is None:fail(404,'NOT_FOUND','The household ingredient was not found.')
        if body.state!=ingredient.state:fail(422,'INGREDIENT_STATE_CONFLICT','The selected ingredient has another food state.')
        profile=db.get(NutrientProfile,ingredient.current_profile_id) if ingredient.current_profile_id else None
        if profile is None:fail(422,'NUTRITION_SOURCE_UNAVAILABLE','The selected ingredient has no confirmed profile.')
    elif body.food_entry_id:
        food=db.get(FoodEntry,body.food_entry_id)
        if food is None:fail(404,'NOT_FOUND','The public food was not found.')
        dataset=db.get(FoodDataset,food.dataset_id)
        ingredient=db.scalar(select(Ingredient).where(Ingredient.household_id==household_id,Ingredient.identity_key=='bls:'+food.source_key,Ingredient.state==body.state))
        if ingredient is None:
            ingredient=Ingredient(household_id=household_id,identity_key='bls:'+food.source_key,canonical_name=food.name_de,state=body.state,updated_at=now)
            db.add(ingredient);db.flush();created_ingredient=True
        profile=db.scalar(select(NutrientProfile).where(NutrientProfile.household_id==household_id,NutrientProfile.ingredient_id==ingredient.id,NutrientProfile.food_entry_id==food.id))
        if profile is None:
            profile=NutrientProfile(household_id=household_id,ingredient_id=ingredient.id,food_entry_id=food.id,source='bls',source_version=dataset.version+'/'+dataset.release+'/'+dataset.digest,
                source_label=food.name_de,basis_g=Decimal(100),**{metric:getattr(food,metric) for metric in METRICS},confirmed=True,provenance=food.provenance,updated_at=now)
            db.add(profile);db.flush()
        add_alias(db,ingredient,food.name_de,'de',now);add_alias(db,ingredient,food.name_en,'en',now)
    elif body.custom_profile:
        custom=body.custom_profile
        ingredient=db.get(Ingredient,line.ingredient_id) if line.ingredient_id else None
        if ingredient is None or ingredient.state!=body.state or not ingredient.identity_key.startswith('custom:') or ingredient.canonical_name!=custom.name:
            ingredient=Ingredient(household_id=household_id,identity_key='custom:'+str(uuid4()),canonical_name=custom.name,state=body.state,updated_at=now)
            db.add(ingredient);db.flush();created_ingredient=True
        profile=NutrientProfile(household_id=household_id,ingredient_id=ingredient.id,source=custom.source,source_version=str(uuid4()),source_label=custom.source_label,
            basis_g=Decimal(custom.basis_g),**{metric:Decimal(getattr(custom,metric)) if getattr(custom,metric) is not None else None for metric in METRICS},confirmed=True,updated_at=now)
        db.add(profile);db.flush()
    if body.confirmed and (profile is None or not profile.confirmed):fail(422,'NUTRITION_SOURCE_UNAVAILABLE','Confirm the profile before using its values.')
    if ingredient:
        ingredient.current_profile_id=profile.id if profile else None
        if not created_ingredient:ingredient.revision+=1
        ingredient.updated_at=now
        add_alias(db,ingredient,line.raw_line,'und',now)
    line.ingredient_id=ingredient.id if ingredient else None;line.profile_id=profile.id if profile else None
    line.edible_g=Decimal(body.edible_g) if body.edible_g is not None else None
    line.purchase_qty=Decimal(body.purchase_qty) if body.purchase_qty is not None else None;line.purchase_unit=body.purchase_unit
    line.mapping_origin=None
    line.confirmed=body.confirmed;line.revision+=1;line.updated_at=now
    line.purchase_confirmed=bool(body.confirmed and ingredient and ingredient.state!='unknown' and body.purchase_qty is not None)
    record.revision+=1;record.updated_at=now;db.flush()
    return nutrition_view(db,household_id,record.id)


def preferences(db,household_id,recipe_id,body,now):
    record=recipe(db,household_id,recipe_id)
    if record.revision!=body.expected_revision:fail(409,'STALE_REVISION','Reload recipe nutrition before changing sources.')
    preference=db.scalar(select(RecipeNutritionPreference).where(RecipeNutritionPreference.household_id==household_id,RecipeNutritionPreference.recipe_id==recipe_id))
    if preference is None:
        preference=RecipeNutritionPreference(household_id=household_id,recipe_id=recipe_id,updated_at=now);db.add(preference)
    else:preference.revision+=1;preference.updated_at=now
    if body.source_choices is not None:
        preference.source_choices=body.source_choices;preference.based_on_version_id=record.current_version_id
    if body.manual_tags is not None:preference.manual_tags=body.manual_tags
    record.revision+=1;record.updated_at=now;db.flush()
    return nutrition_view(db,household_id,recipe_id)


def targets_view(db,context):
    row=db.scalar(select(NutritionTarget).where(NutritionTarget.household_id==context.household.id,NutritionTarget.membership_id==context.membership.id))
    return TargetView(revision=row.revision if row else 0,share_with_planner=bool(row and row.share_with_planner),**{metric:decimal_string(getattr(row,metric)) if row else None for metric in ('kcal','protein_g','fibre_g')})


def save_targets(db,context,body,now):
    row=db.scalar(select(NutritionTarget).where(NutritionTarget.household_id==context.household.id,NutritionTarget.membership_id==context.membership.id))
    if (row.revision if row else 0)!=body.expected_revision:fail(409,'STALE_REVISION','Reload personal targets before saving.')
    if row is None:row=NutritionTarget(household_id=context.household.id,membership_id=context.membership.id,updated_at=now);db.add(row)
    else:row.revision+=1;row.updated_at=now
    for metric in ('kcal','protein_g','fibre_g'):setattr(row,metric,Decimal(getattr(body,metric)) if getattr(body,metric) is not None else None)
    if body.share_with_planner is not None:row.share_with_planner=body.share_with_planner
    db.flush();return targets_view(db,context)


def save_settings(db,context,body,now):
    row=db.scalar(select(NutritionSettings).where(NutritionSettings.household_id==context.household.id))
    if (row.revision if row else 0)!=body.expected_revision:fail(409,'STALE_REVISION','Reload density settings before saving.')
    if row is None:row=NutritionSettings(household_id=context.household.id,updated_at=now);db.add(row)
    else:row.revision+=1;row.updated_at=now
    for field in ('protein_thresholds','fibre_thresholds','protein_tags','fibre_tags'):setattr(row,field,getattr(body,field))
    db.flush();return settings_view(db,context.household.id)

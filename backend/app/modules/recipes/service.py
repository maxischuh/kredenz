import base64
from decimal import Decimal
import json
from uuid import UUID
from sqlalchemy import and_, case, func, or_, select

from app.core.errors import fail
from app.core.storage import Storage
from app.modules.recipes.models import Media, Recipe, RecipeOverride, RecipeVersion
from app.modules.recipes.nutrition import decimal_string
from app.modules.recipes import facts, search
from app.modules.nutrition.effective import RecipeSources,recipe_nutrition
from app.modules.recipes.schemas import FactsView, LineGroup, MediaView, RecipeCard, RecipeDetail, RecipeList


def _recipe(db, household_id, recipe_id, lock=False):
    statement=select(Recipe).where(Recipe.household_id==household_id,Recipe.id==recipe_id,Recipe.archived_at.is_(None))
    recipe=db.scalar(statement.with_for_update() if lock else statement)
    if recipe is None:
        fail(404,'NOT_FOUND','The recipe was not found.')
    return recipe


def _parts(db, recipe):
    version=db.get(RecipeVersion,recipe.current_version_id)
    override=db.scalar(select(RecipeOverride).where(RecipeOverride.household_id==recipe.household_id,RecipeOverride.recipe_id==recipe.id,RecipeOverride.field=='servings'))
    servings=Decimal(override.value_json) if override else version.servings
    return version,override,servings


def _media_url(household_id, media_id, thumbnail=False):
    return f'/api/v1/households/{household_id}/media/{media_id}' + ('?thumbnail=true' if thumbnail else '')


def cards(db, household_id, pairs):
    """Build cards for ``(recipe, version)`` rows of one household with a fixed number of queries."""
    if not pairs:
        return []
    sources=RecipeSources(db,household_id,pairs)
    known=facts.for_recipes(db,household_id,pairs)
    first={}
    for version_id,media_id in db.execute(select(Media.version_id,Media.id).where(Media.household_id==household_id,Media.version_id.in_({version.id for _,version in pairs})).order_by(Media.position)):
        first.setdefault(version_id,media_id)
    result=[]
    for recipe,version in pairs:
        _,servings,_,_,_,preference=sources.parts(recipe,version)
        nutrition,_,_,_=recipe_nutrition(db,recipe,version,sources)
        result.append(RecipeCard(manual_tags=preference.manual_tags if preference else [],id=recipe.id,revision=recipe.revision,title=version.title,servings=decimal_string(servings),
            total_min=version.total_min,thumbnail_url=_media_url(household_id,first[version.id],True) if version.id in first else None,
            tags=version.categories,nutrition=nutrition,active_min=known[recipe.id].active_min,dish_types=known[recipe.id].dish_types,
            treat=known[recipe.id].treat,type_origin=known[recipe.id].origin,cuisine=known[recipe.id].cuisine,
            cuisine_origin=known[recipe.id].cuisine_origin,servings_estimated=known[recipe.id].servings_estimated))
    return result


def list_recipes(db, household_id, cursor, limit, filters=search.Filters()):
    statement=select(Recipe,RecipeVersion).join(RecipeVersion, and_(RecipeVersion.household_id==Recipe.household_id,RecipeVersion.id==Recipe.current_version_id)).where(Recipe.household_id==household_id,Recipe.archived_at.is_(None))
    order,titles,others=[RecipeVersion.title,Recipe.id],[],[]
    if filters:
        titles,others=search.find(*facts.current(db,household_id),filters)
        statement=statement.where(Recipe.id.in_([*titles,*others]))
        # A word in the title is a better answer than the same word among the ingredients.
        if titles and others:
            order.insert(0,case((Recipe.id.in_(titles),0),else_=1))
    total=db.scalar(select(func.count()).select_from(statement.with_only_columns(Recipe.id,maintain_column_froms=True).subquery()))
    if cursor:
        try:
            payload=json.loads(base64.b64decode(cursor+'='*(-len(cursor)%4),altchars=b'-_',validate=True))
            if not isinstance(payload,list) or len(payload)!=2 or not all(isinstance(value,str) for value in payload):
                raise ValueError('Invalid cursor shape')
            recipe_id,version_id=UUID(payload[0]),UUID(payload[1])
            position=db.scalar(select(RecipeVersion).where(RecipeVersion.household_id==household_id,RecipeVersion.recipe_id==recipe_id,RecipeVersion.id==version_id))
            if position is None:
                raise ValueError('Unknown cursor position')
        except (ValueError,TypeError,UnicodeError,RecursionError):
            fail(422,'INVALID_CURSOR','The cursor is invalid.','cursor')
        after=or_(RecipeVersion.title>position.title,and_(RecipeVersion.title==position.title,Recipe.id>recipe_id))
        if len(order)==3:
            reached=0 if recipe_id in titles else 1
            after=or_(order[0]>reached,and_(order[0]==reached,after))
        statement=statement.where(Recipe.id!=recipe_id,after)
    rows=db.execute(statement.order_by(*order).limit(limit+1)).all()
    items=cards(db,household_id,[(recipe,version) for recipe,version in rows[:limit]])
    next_cursor=None
    if len(rows)>limit:
        recipe,version=rows[limit-1]
        next_cursor=base64.urlsafe_b64encode(json.dumps([str(recipe.id),str(version.id)],separators=(',',':')).encode()).decode().rstrip('=')
    return RecipeList(items=items,next_cursor=next_cursor,total=total)


def groups(value: str | None):
    result=[]
    current=LineGroup(title=None,lines=[])
    for line in (value or '').splitlines():
        if line.startswith('#'):
            if current.title is not None or current.lines:
                result.append(current)
            current=LineGroup(title=line.lstrip('#').strip(),lines=[])
        else:
            current.lines.append(line)
    if current.title is not None or current.lines:
        result.append(current)
    return result


def detail(db, settings, household_id, recipe_id, version_id=None):
    recipe=_recipe(db,household_id,recipe_id)
    version,override,servings=_parts(db,recipe)
    if version_id is not None:
        version=db.scalar(select(RecipeVersion).where(RecipeVersion.household_id==household_id,RecipeVersion.recipe_id==recipe_id,RecipeVersion.id==version_id))
        if version is None:
            fail(404,'NOT_FOUND','The recipe version was not found.')
        if override is None:
            servings=version.servings
    warnings=[code for code in version.warnings if not (code=='UNKNOWN_SERVINGS' and override and not override.needs_review)]
    try:
        raw=json.loads(Storage(settings.data_dir).path(version.raw_ref).read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):
        raw={}; warnings.append('SOURCE_UNAVAILABLE')
    known=facts.for_recipes(db,household_id,[(recipe,version)])[recipe.id]
    media=db.scalars(select(Media).where(Media.household_id==household_id,Media.version_id==version.id).order_by(Media.position)).all()
    return RecipeDetail(**cards(db,household_id,[(recipe,version)])[0].model_dump(),recipe_version_id=version.id,original_servings=decimal_string(version.servings),
        description=version.description,prep_min=version.prep_min,cook_min=version.cook_min,ingredients=groups(version.ingredients_raw),instructions=groups(version.instructions_raw),
        notes=raw.get('notes') if isinstance(raw.get('notes'),str) else None,source_url=version.source_url,
        source_title=raw['title'] if isinstance(raw.get('title'),str) and raw['title']!=version.title else None,
        source_label=raw.get('link') if isinstance(raw.get('link'),str) else None,
        source_yield=raw.get('yield') if isinstance(raw.get('yield'),str) else None,nutrition_raw=version.nutrition_raw,warnings=warnings,
        needs_review=bool(override and override.needs_review),facts_revision=known.revision,questions=known.questions,
        media=[MediaView(id=item.id,url=_media_url(household_id,item.id),thumbnail_url=_media_url(household_id,item.id,True)) for item in media])


def patch(db, settings, household_id, recipe_id, body, now):
    recipe=_recipe(db,household_id,recipe_id,lock=True)
    if recipe.revision!=body.expected_revision:
        fail(409,'STALE_REVISION','Reload the current recipe before applying the change.','expected_revision',{'current_revision':recipe.revision})
    override=db.scalar(select(RecipeOverride).where(RecipeOverride.household_id==household_id,RecipeOverride.recipe_id==recipe.id,RecipeOverride.field=='servings'))
    if override is None:
        override=RecipeOverride(household_id=household_id,recipe_id=recipe.id,field='servings',updated_at=now)
        db.add(override)
    else:
        override.revision+=1
    override.value_json=decimal_string(Decimal(body.overrides.servings))
    override.based_on_version_id=recipe.current_version_id
    override.needs_review=False; override.updated_at=now
    row=facts.row_for(db,household_id,recipe.id)
    if row and row.servings_estimated:
        row.servings_estimated=False;row.revision+=1;row.updated_at=now
    recipe.revision+=1; recipe.updated_at=now
    db.flush()
    return detail(db,settings,household_id,recipe_id)


def _facts_view(recipe, version, known, servings):
    return FactsView(recipe_id=recipe.id,title=version.title,revision=known.revision,dish_types=known.dish_types,treat=known.treat,
        type_origin=known.origin,cuisine=known.cuisine,cuisine_origin=known.cuisine_origin,servings_known=servings is not None)


def list_facts(db, household_id):
    pairs,known=facts.current(db,household_id)
    overrides={row.recipe_id:row for row in db.scalars(select(RecipeOverride).where(RecipeOverride.household_id==household_id,RecipeOverride.field=='servings'))}
    from app.modules.plans.service import effective_base
    return [_facts_view(recipe,version,known[recipe.id],effective_base(db,version,overrides)) for recipe,version in pairs]


def save_facts(db, household_id, recipe_id, body, now):
    known=facts.save(db,household_id,recipe_id,body,now)
    recipe=_recipe(db,household_id,recipe_id)
    version,_,servings=_parts(db,recipe)
    return _facts_view(recipe,version,known,servings)

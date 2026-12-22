"""Preserve source ingredient lines; offer only unambiguous mass suggestions."""
from collections import Counter
from uuid import uuid4
from decimal import Decimal
import re
import unicodedata
from sqlalchemy import select
from app.modules.nutrition.models import RecipeIngredient
from app.modules.recipes.models import RecipeVersion


def alias_key(value:str)->str:
    return ' '.join(unicodedata.normalize('NFKC',value).casefold().split())


def source_lines(value:str|None):
    return [(position,line) for position,line in enumerate((value or '').splitlines()) if line.strip() and not line.startswith('#')]


def mass_suggestion(line:str)->Decimal|None:
    matched=re.match(r'^\s*(\d+(?:[.,]\d+)?)\s*(kg|g)\b',line,re.I)
    if not matched:return None
    value=Decimal(matched[1].replace(',','.'))*(1000 if matched[2].lower()=='kg' else 1)
    if not 0<value<Decimal('10000000000'):return None
    fraction=format(value,'f').partition('.')[2].rstrip('0')
    return value if len(fraction)<=4 else None


def add_source_lines(db,version,now,previous_version_id=None):
    previous=db.get(RecipeVersion,previous_version_id) if previous_version_id else None
    old=db.scalars(select(RecipeIngredient).where(RecipeIngredient.household_id==version.household_id,RecipeIngredient.recipe_version_id==previous_version_id)).all() if previous else []
    old_counts=Counter(row.raw_line for row in old);new_lines=source_lines(version.ingredients_raw)
    new_counts=Counter(line for _,line in new_lines);positions={row.position:row for row in old};used=set()
    reserved={row.id for row in old if old_counts[row.raw_line]==1 and new_counts[row.raw_line]==1}
    same=previous is not None and previous.ingredients_raw==version.ingredients_raw
    for position,line in new_lines:
        baseline=positions.get(position) if same else next((row for row in old if row.raw_line==line and old_counts[line]==1 and new_counts[line]==1 and row.id not in used),None)
        unchanged=baseline is not None and baseline.raw_line==line
        if baseline is None:
            candidate=positions.get(position)
            if candidate and candidate.id not in used and candidate.id not in reserved:baseline=candidate
        fields={}
        if baseline:
            used.add(baseline.id)
            fields={field:getattr(baseline,field) for field in ('ingredient_id','profile_id','edible_g','purchase_qty','purchase_unit','mapping_origin')}
        new_line=RecipeIngredient(id=uuid4(),household_id=version.household_id,recipe_version_id=version.id,position=position,raw_line=line,
            confirmed=bool(baseline and unchanged and baseline.confirmed),
            purchase_confirmed=bool(baseline and unchanged and baseline.purchase_confirmed and previous.servings==version.servings),updated_at=now,**fields)
        db.add(new_line)
        if baseline:
            from app.modules.inventory.models import RecipeComponent
            old_component=db.scalar(select(RecipeComponent).where(RecipeComponent.household_id==version.household_id,RecipeComponent.source_line_id==baseline.id))
            if old_component:
                db.flush()
                db.add(RecipeComponent(household_id=version.household_id,recipe_version_id=version.id,source_line_id=new_line.id,
                    component_version_id=old_component.component_version_id,output_quantity=old_component.output_quantity,unit=old_component.unit,
                    confirmed=bool(old_component.confirmed and unchanged and previous.servings==version.servings),updated_at=now))

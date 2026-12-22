"""Apply a ``kredenz-recipes`` file: enrich known recipes, create new ones, keep every human decision."""
from collections import defaultdict
from decimal import Decimal
import hashlib
import json

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.storage import Storage
from app.modules.imports.models import ImportItem, RecipeImport
from app.modules.imports.parser import ImportFailure, limit, parse_recipe
from app.modules.imports.recipe_format import FormatError, ProductEstimate, RecipeEntry, read_entries, read_products
from app.modules.imports.schemas import ImportMessage, ImportReport
from app.modules.nutrition.estimates import Estimates
from app.modules.nutrition.ingredients import alias_key
from app.modules.nutrition.models import Ingredient, IngredientAlias, RecipeIngredient
from app.modules.nutrition.service import add_alias
from app.modules.recipes.facts import row_for
from app.modules.recipes.models import Recipe, RecipeFacts, RecipeOverride, RecipeVersion
from app.modules.recipes.nutrition import decimal_string

SOURCE = 'agent'


def _recipe(db, household_id, key):
    """A Mela recipe wins over an agent recipe with the same ID."""
    rows = {row.source: row for row in db.scalars(select(Recipe).where(
        Recipe.household_id == household_id, Recipe.source_key == key, Recipe.source.in_(('mela', SOURCE))).with_for_update())}
    return rows.get('mela') or rows.get(SOURCE)


def _source(entry):
    """Express a new recipe in the source fields every other recipe already uses."""
    new, lines, group = entry.new, [], None
    for item in entry.ingredients:
        if item.group != group:
            group = item.group
            lines.append('# '+(group or ''))
        lines.append(item.line)
    raw = {'id': entry.id, 'title': entry.title, 'ingredients': '\n'.join(lines), 'instructions': '\n'.join(new.instructions),
           'link': new.url or new.source, 'text': new.description, 'nutrition': new.nutrition,
           'notes': '\n'.join(part for part in (new.source if new.url else None, new.notes) if part),
           'yield': decimal_string(entry.servings.amount) if entry.servings and entry.servings.basis == 'stated' else None,
           **{key: f'{value} min' if value is not None else None for key, value in
              (('prepTime', new.prep_min), ('cookTime', new.cook_min), ('totalTime', new.total_min))}}
    return json.dumps({key: value for key, value in raw.items() if value}, ensure_ascii=False).encode()


class Pantry:
    """Household ingredients by name, so one product stays one shopping entry across all recipes."""

    def __init__(self, db, household_id, now):
        self.db, self.household_id, self.now = db, household_id, now
        self.known = defaultdict(dict)
        rows = {row.id: row for row in db.scalars(select(Ingredient).where(Ingredient.household_id == household_id, Ingredient.state != 'unknown'))}
        for row in rows.values():
            self.known[alias_key(row.canonical_name)][row.id] = row
        for alias in db.scalars(select(IngredientAlias).where(IngredientAlias.household_id == household_id)):
            if alias.ingredient_id in rows:
                self.known[alias.alias_key][alias.ingredient_id] = rows[alias.ingredient_id]

    def find(self, item):
        """Return the ingredient, or None when several existing ones share the name."""
        key = alias_key(item.name)
        matches = self.known[key]
        own = [row for row in matches.values() if row.identity_key == 'agent:'+hashlib.sha256(key.encode()).hexdigest()]
        if own:
            return own[0]
        if len(matches) > 1:
            return None
        if matches:
            return next(iter(matches.values()))
        row = Ingredient(household_id=self.household_id, identity_key='agent:'+hashlib.sha256(key.encode()).hexdigest(), canonical_name=item.name,
                         state='frozen' if item.section == 'frozen' else 'as_sold', category=item.section, default_unit=item.unit or 'g', updated_at=self.now)
        self.db.add(row)
        self.db.flush()
        add_alias(self.db, row, item.name, 'und', self.now)
        matches[row.id] = row
        return row


def _lines(db, version, entry, pantry, now, warnings):
    from app.modules.inventory.models import RecipeComponent
    rows = defaultdict(list)
    for row in db.scalars(select(RecipeIngredient).where(RecipeIngredient.household_id == version.household_id,
                          RecipeIngredient.recipe_version_id == version.id).order_by(RecipeIngredient.position)):
        rows[row.raw_line.strip()].append(row)
    replaced = set(db.scalars(select(RecipeComponent.source_line_id).where(RecipeComponent.household_id == version.household_id,
                                                                          RecipeComponent.recipe_version_id == version.id)))
    unknown = False
    for item in entry.ingredients:
        matching = rows[item.line.strip()]
        if not matching:
            unknown = True
            continue
        row = matching.pop(0)
        # A person's mapping or component replacement always wins.
        if row.id in replaced or (row.mapping_origin != SOURCE and (row.ingredient_id or row.confirmed or row.purchase_confirmed)):
            continue
        ingredient = pantry.find(item) if item.name else None
        amount, unit = (Decimal(0), item.unit or 'g') if item.to_taste else (item.amount, item.unit)
        target = ingredient.id if ingredient else None
        # A changed product or amount makes earlier nutrition of this line stale.
        if (row.ingredient_id, row.purchase_qty, row.purchase_unit) != (target, amount, unit if amount is not None else None):
            row.profile_id, row.edible_g, row.confirmed = None, None, False
        row.ingredient_id = target
        row.purchase_qty, row.purchase_unit = amount, unit if amount is not None else None
        row.purchase_confirmed = item.certain and ingredient is not None and amount is not None and unit is not None
        row.mapping_origin, row.revision, row.updated_at = SOURCE, row.revision+1, now
    if unknown:
        warnings.append('INGREDIENT_LINE_CHANGED')
    if any(rows.values()) or any(not item.certain for item in entry.ingredients):
        warnings.append('INGREDIENTS_NEED_REVIEW')


def _servings(db, recipe, version, entry, row, now, warnings):
    """Fill a missing yield. A stated source yield and a person's correction stay untouched."""
    override = db.scalar(select(RecipeOverride).where(RecipeOverride.household_id == recipe.household_id,
                                                      RecipeOverride.recipe_id == recipe.id, RecipeOverride.field == 'servings'))
    if version.servings is not None or (override and not row.servings_estimated):
        return
    if entry.servings is None:
        warnings.append('UNKNOWN_SERVINGS')
        return
    if override is None:
        override = RecipeOverride(household_id=recipe.household_id, recipe_id=recipe.id, field='servings')
        db.add(override)
    else:
        override.revision += 1
    override.value_json, override.based_on_version_id = decimal_string(entry.servings.amount), version.id
    override.needs_review, override.updated_at = False, now
    row.servings_estimated = True


def _apply(db, storage, household_id, raw, pantry, estimates, now, limits):
    from app.modules.imports.service import _save_recipe
    entry, warnings = RecipeEntry.model_validate(raw), []
    recipe = _recipe(db, household_id, entry.id)
    result = 'updated'
    if entry.new and (recipe is None or recipe.source == SOURCE):
        data = _source(entry)
        parsed = parse_recipe(data)
        # A printed source such as "Book, p. 12" is a label, not a broken link.
        parsed.warnings = [code for code in parsed.warnings if code not in ('INVALID_SOURCE_URL', 'UNKNOWN_SERVINGS')]
        result = _save_recipe(db, storage, household_id, parsed, data, now, limits, source=SOURCE)
        recipe = _recipe(db, household_id, entry.id)
    elif recipe is None:
        raise ImportFailure('UNKNOWN_RECIPE')
    version = db.get(RecipeVersion, recipe.current_version_id)
    # Estimates are applied separately, so they never make a recipe's facts look changed.
    facts = entry.model_dump_json(exclude={'ingredients': {'__all__': {'eaten_g'}}})
    digest = hashlib.sha256((str(version.id)+facts).encode()).hexdigest()
    row = row_for(db, household_id, recipe.id)
    if row and row.agent_digest == digest:
        if not estimates.apply(version, entry.ingredients, alias_key):
            return entry, 'unchanged', warnings
        recipe.revision += 1
        recipe.updated_at = now
        db.flush()
        return entry, 'updated', warnings
    if row is None:
        row = RecipeFacts(household_id=household_id, recipe_id=recipe.id, origin=SOURCE, treat=entry.treat, dish_types=entry.dish_types, servings_estimated=False)
        db.add(row)
    else:
        row.revision += 1
        if row.origin != 'user':
            row.dish_types, row.treat = entry.dish_types, entry.treat
    row.title = version.title = entry.title
    row.good_leftover, row.cuisine, row.active_min = entry.good_leftover, entry.cuisine, entry.active_min
    row.parts, row.questions, row.agent_digest, row.updated_at = entry.parts, entry.questions, digest, now
    _servings(db, recipe, version, entry, row, now, warnings)
    _lines(db, version, entry, pantry, now, warnings)
    estimates.apply(version, entry.ingredients, alias_key)
    recipe.revision += 1
    recipe.updated_at = now
    db.flush()
    return entry, result if result == 'created' else 'updated', warnings


def import_recipes(db, settings, household_id, actor_id, source, limits, clock) -> ImportReport:
    data = source.read(limits.entry_bytes+1)
    if len(data) > limits.entry_bytes:
        limit('entry_bytes', limits.entry_bytes)
    try:
        entries = read_entries(data)
        products = [ProductEstimate.model_validate(raw) for raw in read_products(data)]
    except ValidationError:
        raise ImportFailure('INVALID_RECIPE_FILE') from None
    except FormatError as error:
        raise ImportFailure(str(error)) from None
    if len(entries) > limits.entries:
        limit('entries', limits.entries)
    now = clock()
    record = RecipeImport(household_id=household_id, actor_id=actor_id, file_digest=hashlib.sha256(data).hexdigest(),
                          started_at=now, status='running', counts={}, updated_at=now)
    db.add(record)
    db.flush()
    counts, messages = dict(created=0, updated=0, unchanged=0, failed=0, warnings=0), []
    storage, pantry = Storage(settings.data_dir), Pantry(db, household_id, now)
    products = {alias_key(product.name): product for product in products}
    estimates = Estimates(db, household_id, products, now)
    ids = [raw.get('id') if isinstance(raw, dict) else None for raw in entries]
    for index, raw in enumerate(entries, 1):
        key = ids[index-1] if isinstance(ids[index-1], str) else None
        result, error, warnings = 'failed', None, []
        before = len(db.info.get('created_files', []))
        try:
            if key and ids.count(key) > 1:
                raise ImportFailure('CONFLICTING_SOURCE_ID')
            with db.begin_nested():
                _, result, warnings = _apply(db, storage, household_id, raw, pantry, estimates, now, limits)
        except (ImportFailure, ValidationError, SQLAlchemyError, OSError, ValueError) as reason:
            result, warnings = 'failed', []
            error = reason.code if isinstance(reason, ImportFailure) else 'INVALID_RECIPE_ENTRY' if isinstance(reason, ValidationError) else 'IMPORT_ITEM_FAILED'
            files = db.info.get('created_files', [])
            for path in files[before:]:
                path.unlink(missing_ok=True)
            del files[before:]
            # The rolled back savepoint may have created ingredients this cache still holds.
            pantry = Pantry(db, household_id, now)
            estimates = Estimates(db, household_id, products, now)
        counts[result] += 1
        counts['warnings'] += len(warnings)
        if error:
            messages.append(ImportMessage(entry_index=index, code=error, severity='error'))
        messages += [ImportMessage(entry_index=index, code=code, severity='warning') for code in warnings]
        db.add(ImportItem(household_id=household_id, import_id=record.id, entry_index=index, source_key=key,
                          result=result, error_code=error, warnings=warnings, updated_at=now))
    record.counts = counts
    record.status = 'failed' if counts['failed'] == len(entries) else 'partial' if counts['failed'] else 'completed'
    record.completed_at = record.updated_at = clock()
    db.flush()
    return ImportReport(import_id=record.id, **counts, errors=messages)

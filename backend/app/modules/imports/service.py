import hashlib
import json
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.storage import Storage
from app.modules.nutrition.ingredients import add_source_lines
from app.modules.imports.images import display_images, validate_images
from app.modules.imports.models import ImportItem, RecipeImport
from app.modules.imports.parser import ImportFailure, ImportLimits, parse_recipe, preflight, read_entry
from app.modules.imports.schemas import ImportMessage, ImportReport
from app.modules.recipes.models import Media, Recipe, RecipeOverride, RecipeVersion


def import_limits(settings) -> ImportLimits:
    return ImportLimits(settings.max_upload_bytes, settings.max_expanded_bytes,
                        settings.max_import_entries, settings.max_entry_bytes, settings.max_image_pixels)


def _text(raw, key):
    return raw.get(key) if isinstance(raw.get(key), str) else None


def _title(db, storage, recipe, raw):
    """Keep a corrected title across Mela updates unless the recipe was renamed in Mela itself."""
    from app.modules.recipes.facts import row_for
    row = row_for(db, recipe.household_id, recipe.id)
    if recipe.source != 'mela' or row is None or row.title is None or recipe.current_version_id is None:
        return raw['title']
    try:
        previous = json.loads(storage.path(db.get(RecipeVersion, recipe.current_version_id).raw_ref).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return row.title
    return row.title if previous.get('title') == raw['title'] else raw['title']


def _save_recipe(db, storage, household_id, parsed, data, now, limits, source='mela'):
    recipe = db.scalar(select(Recipe).where(Recipe.household_id == household_id,
                                            Recipe.source == source, Recipe.source_key == parsed.raw['id']).with_for_update())
    if recipe and recipe.current_version_id:
        current = db.get(RecipeVersion, recipe.current_version_id)
        if current.digest == parsed.digest:
            return 'unchanged'
    result = 'updated' if recipe else 'created'
    if recipe is None:
        recipe = Recipe(household_id=household_id, source=source, source_key=parsed.raw['id'], updated_at=now)
        db.add(recipe); db.flush()
    title = _title(db, storage, recipe, parsed.raw)
    known = db.scalar(select(RecipeVersion).where(RecipeVersion.household_id == household_id,
                                                RecipeVersion.recipe_id == recipe.id, RecipeVersion.digest == parsed.digest))
    if known is None:
        raw = parsed.raw
        categories = raw.get('categories', [])
        version = RecipeVersion(household_id=household_id, recipe_id=recipe.id, digest=parsed.digest,
            raw_ref=storage.write('originals','json',data,db), title=title, servings=parsed.servings,
            prep_min=parsed.prep_min, cook_min=parsed.cook_min, total_min=parsed.total_min,
            description=_text(raw,'text'), categories=categories if isinstance(categories,list) and all(isinstance(item,str) for item in categories) else [],
            ingredients_raw=_text(raw,'ingredients'), instructions_raw=_text(raw,'instructions'), nutrition_raw=_text(raw,'nutrition'),
            source_url=parsed.source_url, warnings=parsed.warnings, updated_at=now)
        db.add(version); db.flush()
        add_source_lines(db,version,now,recipe.current_version_id)
        for position, suffix, mime, image, thumbnail in display_images(parsed, limits.image_pixels):
            db.add(Media(household_id=household_id, version_id=version.id, position=position, mime=mime,
                         storage_key=storage.write('images',suffix,image,db),
                         thumbnail_key=storage.write('thumbnails',suffix,thumbnail,db), byte_size=len(image), updated_at=now))
        db.flush()
    else:
        version = known
        version.title = title
    for override in db.scalars(select(RecipeOverride).where(RecipeOverride.household_id == household_id,
                                                           RecipeOverride.recipe_id == recipe.id)):
        based = db.get(RecipeVersion, override.based_on_version_id)
        try:
            baseline = json.loads(storage.path(based.raw_ref).read_text(encoding='utf-8-sig'))
            source_field = {'servings':'yield'}.get(override.field, override.field)
            changed = baseline.get(source_field) != parsed.raw.get(source_field)
        except (OSError,ValueError):
            changed = True
        if changed and not override.needs_review:
            override.needs_review = True; override.revision += 1; override.updated_at = now
    recipe.current_version_id = version.id
    if result == 'updated':
        recipe.revision += 1
    recipe.updated_at = now
    db.flush()
    return result


def import_file(db, settings, household_id, actor_id, source, filename, clock) -> ImportReport:
    limits = import_limits(settings)
    if filename.casefold().endswith('.json'):
        from app.modules.imports.recipe_import import import_recipes
        return import_recipes(db, settings, household_id, actor_id, source, limits, clock)
    # Preflight reads every entry, CRC and global/image limit before any persistent writes.
    entries = preflight(source, filename, limits, lambda parsed: validate_images(parsed, limits.image_pixels))
    source.seek(0)
    digest = hashlib.sha256()
    while chunk := source.read(65536):
        digest.update(chunk)
    now = clock()
    record = RecipeImport(household_id=household_id, actor_id=actor_id, file_digest=digest.hexdigest(),
                          started_at=now, status='running', counts={}, updated_at=now)
    db.add(record); db.flush()
    counts = dict(created=0, updated=0, unchanged=0, failed=0, warnings=0)
    messages = []
    storage = Storage(settings.data_dir)
    for entry in entries:
        result, error = 'failed', entry.error
        if error is None:
            before = len(db.info.get('created_files', []))
            try:
                data = read_entry(source, entry, limits)
                parsed = parse_recipe(data)
                parsed.warnings = entry.warnings
                with db.begin_nested():
                    result = _save_recipe(db, storage, household_id, parsed, data, clock(), limits)
            except (SQLAlchemyError, OSError, ImportFailure, ValueError):
                error = 'IMPORT_ITEM_FAILED'
                files = db.info.get('created_files', [])
                for path in files[before:]:
                    path.unlink(missing_ok=True)
                del files[before:]
        counts[result] += 1
        counts['warnings'] += len(entry.warnings)
        if error:
            messages.append(ImportMessage(entry_index=entry.index, code=error, severity='error'))
        messages += [ImportMessage(entry_index=entry.index,code=warning,severity='warning') for warning in entry.warnings]
        db.add(ImportItem(household_id=household_id, import_id=record.id, entry_index=entry.index,
                          source_key=entry.source_key, result=result, error_code=error, warnings=entry.warnings, updated_at=clock()))
    record.counts = counts
    record.status = 'failed' if counts['failed'] and not any(counts[key] for key in ('created','updated','unchanged')) else ('partial' if counts['failed'] else 'completed')
    record.completed_at = clock(); record.updated_at = record.completed_at
    db.flush()
    return ImportReport(import_id=record.id, **counts, errors=messages)

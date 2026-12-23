"""Import one recipe from the address of a web page."""
import base64
from dataclasses import dataclass
import hashlib
import json

from sqlalchemy import select

from app.core.storage import Storage
from app.modules.imports.images import validate_images
from app.modules.imports.models import ImportItem, RecipeImport
from app.modules.imports.parser import ImportFailure, parse_recipe
from app.modules.imports.schemas import WebImportResult
from app.modules.imports.web_recipe import address_key, read_page
from app.modules.recipes.models import Recipe, RecipeVersion

SOURCE = 'web'


@dataclass
class WebPage:
    raw: dict
    digest: str
    photos: list[str]
    photo: bytes | None


def download_recipe(fetch, url: str) -> WebPage:
    page = fetch(url)
    raw, photos = read_page(page.body, page.content_type, page.url)
    photo = None
    for address in photos[:3]:
        try:
            photo = fetch(address, image=True).body
            break
        except ImportFailure:
            # A missing photo never costs the recipe.
            continue
    return WebPage(raw, hashlib.sha256(page.body).hexdigest(), photos, photo)


def _current(db, household_id):
    return db.execute(select(Recipe, RecipeVersion).join(RecipeVersion, (RecipeVersion.household_id == Recipe.household_id)
        & (RecipeVersion.id == Recipe.current_version_id)).where(Recipe.household_id == household_id, Recipe.archived_at.is_(None)))


def _usable(photo: bytes, maximum_pixels: int) -> bool:
    candidate = parse_recipe(json.dumps({'id': 'photo', 'title': 'photo', 'images': [base64.b64encode(photo).decode()]}).encode())
    try:
        return not validate_images(candidate, maximum_pixels)
    except ImportFailure:
        return False


def _photos(storage, version, page, maximum_pixels):
    """Return the photo of the page, or keep the one an earlier import saved."""
    if page.photo is not None and _usable(page.photo, maximum_pixels):
        return [base64.b64encode(page.photo).decode()], []
    if not page.photos:
        return [], []
    try:
        earlier = json.loads(storage.path(version.raw_ref).read_text(encoding='utf-8')).get('images') if version else None
    except (OSError, ValueError):
        earlier = None
    return earlier or [], ['PHOTO_UNAVAILABLE']


def save_recipe(db, settings, household_id, actor_id, page, clock) -> WebImportResult:
    from app.modules.imports.service import _save_recipe, import_limits
    now, limits, storage = clock(), import_limits(settings), Storage(settings.data_dir)
    known = next(((recipe, version) for recipe, version in _current(db, household_id)
                  if version.source_url and address_key(version.source_url) == page.raw['id']), None)
    if known and known[0].source != SOURCE:
        # Already in the library, for example from Mela. A second copy would only split votes and plans.
        recipe, result, warnings = known[0], 'unchanged', []
    else:
        images, warnings = _photos(storage, known[1] if known else None, page, limits.image_pixels)
        data = json.dumps({**page.raw, **({'images': images} if images else {})}, ensure_ascii=False).encode()
        parsed = parse_recipe(data)
        if not parsed.raw.get('instructions'):
            parsed.warnings.append('MISSING_INSTRUCTIONS')
        warnings += parsed.warnings
        result = _save_recipe(db, storage, household_id, parsed, data, now, limits, source=SOURCE)
        recipe = db.scalar(select(Recipe).where(Recipe.household_id == household_id, Recipe.source == SOURCE, Recipe.source_key == parsed.raw['id']))
    counts = {**dict(created=0, updated=0, unchanged=0, failed=0), result: 1, 'warnings': len(warnings)}
    record = RecipeImport(household_id=household_id, actor_id=actor_id, file_digest=page.digest, started_at=now,
                          completed_at=now, status='completed', counts=counts, updated_at=now)
    db.add(record)
    db.flush()
    db.add(ImportItem(household_id=household_id, import_id=record.id, entry_index=1, source_key=page.raw['id'],
                      result=result, warnings=warnings, updated_at=now))
    db.flush()
    return WebImportResult(recipe_id=recipe.id, title=db.get(RecipeVersion, recipe.current_version_id).title, result=result, warnings=warnings)

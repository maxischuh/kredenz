"""One disposable household to try Kredenz with: a fixed set of recipes and a partner who votes by itself.

It is an ordinary household with a mark, so every feature behaves as usual. Real households are
never touched: only rows of the marked household and its two marked users are ever deleted.
"""
from io import BytesIO
import json
from pathlib import Path

from sqlalchemy import delete, select, update

from app.core.models import Base
from app.core.storage import Storage
from app.modules.accounts.models import Household, LoginSession, User, UserAvatar
from app.modules.accounts.service import add_member, create_household, create_user
from app.modules.imports.recipe_format import FORMAT, VERSION
from app.modules.imports.recipe_import import import_recipes
from app.modules.imports.service import import_limits
from app.modules.recipes.models import Media, Recipe, RecipeVersion

NAMES = {'person': 'demo', 'partner': 'demo-partner'}
RECIPES = Path(__file__).with_name('recipes.json')
SOURCE = {'de': 'Kredenz-Demo', 'en': 'Kredenz demo'}
STEP = {'de': 'Demorezept ohne Kochanleitung. Die Werte sind grob gerundet.', 'en': 'Demo recipe without instructions. The values are roughly rounded.'}


def recipe_file(language: str) -> bytes:
    """The demo recipes in the ordinary import format."""
    data = json.loads(RECIPES.read_text())

    def line(key, amount):
        product = data['products'][key]
        text = f'{amount} {product[language]}' if product['unit'] == 'count' else f'{amount} {product["unit"]} {product[language]}'
        return {'line': text, 'name': product[language], 'amount': amount, 'unit': product['unit'], 'section': product['section'], 'certain': True}

    return json.dumps({'format': FORMAT, 'version': VERSION, 'recipes': [
        {'id': 'demo:'+item['id'], 'title': item['title'][language], 'dish_types': [item['type']], 'treat': item['treat'], 'good_leftover': item['leftover'],
         'cuisine': item.get('cuisine'),
         'servings': {'amount': 4, 'basis': 'stated'}, 'ingredients': [line(*entry) for entry in item['items']],
         'new': {'source': SOURCE[language], 'instructions': [STEP[language]], 'total_min': item['minutes'],
                 'nutrition': f'per serving: {item["kcal"]} kcal, {item["protein_g"]} g protein'}} for item in data['recipes']]}).encode()


def find(db) -> Household | None:
    return db.scalar(select(Household).where(Household.demo.is_(True)))


def person(db) -> User | None:
    return db.scalar(select(User).where(User.demo == 'person'))


def clear(db, settings) -> None:
    """Delete the demo household with everything in it, and its files."""
    household = db.scalar(select(Household).where(Household.demo.is_(True)).with_for_update())
    if household is None:
        return
    versions = db.execute(select(RecipeVersion.raw_ref).where(RecipeVersion.household_id == household.id)).scalars().all()
    pictures = db.execute(select(Media.storage_key, Media.thumbnail_key).where(Media.household_id == household.id)).all()
    # Recipes and their versions point at each other.
    db.execute(update(Recipe).where(Recipe.household_id == household.id).values(current_version_id=None))
    for table in reversed(Base.metadata.sorted_tables):
        if 'household_id' in table.c:
            db.execute(delete(table).where(table.c.household_id == household.id))
    db.delete(household)
    db.flush()
    storage = Storage(settings.data_dir)
    # Removed by get_db after the commit, so a failed reset keeps its files.
    db.info.setdefault('obsolete_files', []).extend(storage.path(key) for key in [*versions, *(key for row in pictures for key in row)] if key)


def stop(db, settings) -> None:
    clear(db, settings)
    users = select(User.id).where(User.demo.is_not(None))
    for table in (LoginSession, UserAvatar):
        db.execute(delete(table).where(table.user_id.in_(users)))
    db.execute(delete(User).where(User.demo.is_not(None)))


def account(db, role: str, language: str, now) -> User:
    user = db.scalar(select(User).where(User.demo == role))
    if user is None:
        name, number = NAMES[role], 2
        # A real person may already use the name.
        while db.scalar(select(User.id).where(User.login_normalized == name)):
            name, number = f'{NAMES[role]}-{number}', number+1
        user = create_user(db, name, now)
        user.demo = role
    user.ui_language, user.updated_at = language, now
    db.flush()
    return user


def start(db, settings, language: str, clock) -> None:
    """Set the demo up, or set it back to its first day. Its users stay signed in."""
    clear(db, settings)
    now = clock()
    owner, partner = account(db, 'person', language, now), account(db, 'partner', language, now)
    household = create_household(db, 'Demo', None, 'Europe/Berlin', now)
    household.demo = True
    for user in (owner, partner):
        add_member(db, household.id, user.login_normalized, now)
    db.flush()
    import_recipes(db, settings, household.id, owner.id, BytesIO(recipe_file(language)), import_limits(settings), clock)

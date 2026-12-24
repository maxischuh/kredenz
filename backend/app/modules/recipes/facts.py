"""What a dish is: type, cuisine, treat and preparation facts used to build decks and weeks.

A stored row comes from an agent file or from a person. Without a row the type is a
title-based suggestion, computed on every read and never presented as reviewed.
"""
from dataclasses import dataclass
import re

from sqlalchemy import select

from app.core.errors import fail
from app.modules.recipes import cuisine as cuisines
from app.modules.recipes.models import Recipe, RecipeFacts, RecipeVersion

DISH_TYPES = ('main', 'breakfast', 'snack', 'dessert', 'side', 'sauce', 'drink')
# A production may serve these meal slots. Free-text slots accept every type.
SLOT_TYPES = {'breakfast': {'breakfast'}, 'lunch': {'main'}, 'dinner': {'main'}, 'snack': {'snack', 'dessert'}}

# Checked in this order against the head of the title ("Pasta mit Tomatensauce" is pasta, not sauce).
_RULES = (
    ('main', r'flammkuchen|zwiebelkuchen|reibekuchen|kartoffelkuchen|gemüsekuchen|fischfrikadelle|pizza|burger|curry|suppe|soup|eintopf|stew|auflauf|gratin|lasagne|risotto|pasta|nudel|noodle|spaghetti|gnocchi|spätzle|salat|salad|bowl|pfanne|gulasch|schnitzel|quiche|chili|ramen|taco|burrito|wrap|knödel|dumpling|gyoza|dal\b|daal'),
    ('breakfast', r'frühstück|breakfast|müsli|muesli|granola|porridge|overnight|oatmeal|oats|haferbrei|birchermüsli|shakshuka|rührei|omelett|pancake|pfannkuchen|waffel|waffle|french toast|brötchen|bagel'),
    ('snack', r'snack|riegel\b|\bbars?\b|energy ?ball|energiebäll|cracker|chips|nüsse|popcorn'),
    ('drink', r'smoothie|cocktail|limonade|lemonade|drink\b|punsch|glühwein|eistee|\btee\b|kaffee|coffee|latte|shake\b|sirup|likör|spritz'),
    ('dessert', r'kuchen|torten?(?!ll)\b|cake|cookie|keks|plätzchen|muffin|dessert|\beis\b|eiscreme|ice ?cream|creami\b|sorbet|tiramisu|brownie|schoko|chocolate|mousse|pudding|panna cotta|strudel|stollen|lebkuchen|crumble|streusel|zimtschnecke|cinnamon roll|donut|krapfen|baiser|macaron|crème|kipferl|trüffel|nachtisch|\bsüß(?!kartoffel)'),
    ('sauce', r'sauce|soße|sosse|\bdip\b|dressing|pesto|mayo|aioli|chutney|marinade|hummus|guacamole|salsa|paste\b|gewürzmischung|(?:kräuter|knoblauch|gewürz|nuss)butter\b|marmelade|konfitüre'),
    ('side', r'brote?\b|bread|focaccia|baguette|naan|beilage|\bside\b|püree|pommes|ofenkartoffel|rotkohl|sauerkraut|coleslaw'),
)
_COMPILED = tuple((kind, re.compile(pattern, re.I)) for kind, pattern in _RULES)
_JOIN = re.compile(r'\s(?:mit|in|an|auf|und|zu|with|on|and|&|\+)\s|[,(–:]|\s-\s', re.I)


def suggest_type(title: str, categories=()) -> str:
    head = _JOIN.split(title, maxsplit=1)[0]
    accompaniments = {'sauce', 'side', 'drink'}
    # A sauce, side or drink named after "with" only accompanies the dish.
    texts = [(item, set()) for item in categories if isinstance(item, str)] + [(head, set()), (title, accompaniments)]
    for text, ignored in texts:
        for kind, pattern in _COMPILED:
            if kind not in ignored and pattern.search(text):
                return kind
    return 'main'


@dataclass(frozen=True)
class Facts:
    dish_types: tuple[str, ...]
    treat: bool = False
    origin: str = 'suggested'
    good_leftover: bool | None = None
    active_min: int | None = None
    parts: tuple[str, ...] = ()
    servings_estimated: bool = False
    questions: tuple[str, ...] = ()
    revision: int = 0
    cuisine: str | None = None
    cuisine_origin: str = 'suggested'

    def fits(self, slot: str) -> bool:
        allowed = SLOT_TYPES.get(slot)
        return allowed is None or bool(allowed & set(self.dish_types))


def _cuisine(row: RecipeFacts | None, version: RecipeVersion) -> tuple[str | None, str]:
    if row and row.own_cuisine:
        return None if row.own_cuisine == cuisines.NONE else row.own_cuisine, 'user'
    if row and (labeled := cuisines.of_label(row.cuisine)):
        return labeled, 'agent'
    return cuisines.suggest(version.title, tuple(item for item in version.categories if isinstance(item, str)), version.ingredients_raw or ''), 'suggested'


def of(row: RecipeFacts | None, version: RecipeVersion) -> Facts:
    cuisine, cuisine_origin = _cuisine(row, version)
    if row is None:
        return Facts((suggest_type(version.title, version.categories),), cuisine=cuisine, cuisine_origin=cuisine_origin)
    # An agent may know the preparation facts while the type is still only suggested.
    return Facts(tuple(row.dish_types), row.treat, row.origin, row.good_leftover, row.active_min, tuple(row.parts),
                 row.servings_estimated, tuple(row.questions), row.revision, cuisine, cuisine_origin)


def for_recipes(db, household_id, pairs) -> dict:
    """Facts by recipe ID for ``(recipe, version)`` rows with one query."""
    ids = [recipe.id for recipe, _ in pairs]
    rows = {row.recipe_id: row for row in db.scalars(select(RecipeFacts).where(
        RecipeFacts.household_id == household_id, RecipeFacts.recipe_id.in_(ids)))} if ids else {}
    return {recipe.id: of(rows.get(recipe.id), version) for recipe, version in pairs}


def current(db, household_id):
    """Every unarchived recipe with its current version and facts, ordered by title."""
    pairs = [(recipe, version) for recipe, version in db.execute(select(Recipe, RecipeVersion).join(
        RecipeVersion, (RecipeVersion.household_id == Recipe.household_id) & (RecipeVersion.id == Recipe.current_version_id)).where(
        Recipe.household_id == household_id, Recipe.archived_at.is_(None)).order_by(RecipeVersion.title, Recipe.id))]
    return pairs, for_recipes(db, household_id, pairs)


def row_for(db, household_id, recipe_id):
    return db.scalar(select(RecipeFacts).where(RecipeFacts.household_id == household_id, RecipeFacts.recipe_id == recipe_id))


def save(db, household_id, recipe_id, body, now):
    """Record a person's decision. Later agent files keep it."""
    recipe = db.scalar(select(Recipe).where(Recipe.household_id == household_id, Recipe.id == recipe_id, Recipe.archived_at.is_(None)))
    if recipe is None:
        fail(404, 'NOT_FOUND', 'The recipe was not found.')
    row = row_for(db, household_id, recipe_id)
    if (row.revision if row else 0) != body.expected_revision:
        fail(409, 'STALE_REVISION', 'Reload the recipe before changing its type.')
    if row is None:
        row = RecipeFacts(household_id=household_id, recipe_id=recipe_id)
        db.add(row)
    else:
        row.revision += 1
    row.dish_types, row.treat, row.origin, row.updated_at = list(body.dish_types), body.treat, 'user', now
    # Older clients and the type list do not mention the cuisine; then it stays as it is.
    if body.cuisine is not None:
        row.own_cuisine = body.cuisine
    db.flush()
    return of(row, db.get(RecipeVersion, recipe.current_version_id))

"""Choose a small voting deck that covers the week instead of the whole library."""
from datetime import timedelta
from random import Random

from sqlalchemy import select

from app.modules.plans import needs as week_needs
from app.modules.plans.models import Plan, PlannedMeal
from app.modules.plans.service import effective_base
from app.modules.recipes import facts
from app.modules.recipes.models import RecipeOverride, RecipeVersion
from app.modules.recipes.service import cards
from app.modules.rounds.models import Round
from app.modules.rounds.schemas import DeckGroup, DeckSuggestion

LOOK_BACK = timedelta(days=28)
TREAT_MAINS = 2


def deck_size(needed: int) -> int:
    """Two options per dish to cook, so a few vetoes still leave a full week."""
    return needed*2


def avoided(db, household_id, week_start):
    """Recipes cooked or jointly rejected in the last four weeks.

    Rejections come only from rounds whose aggregate results every member can already
    see, so the deck never hints at an individual or unfinished vote.
    """
    from app.modules.rounds.service import results
    since = week_start-LOOK_BACK
    recipes = set(db.scalars(select(RecipeVersion.recipe_id).join(PlannedMeal, (PlannedMeal.household_id == RecipeVersion.household_id) & (
        PlannedMeal.recipe_version_id == RecipeVersion.id)).join(Plan, (Plan.household_id == PlannedMeal.household_id) & (Plan.id == PlannedMeal.plan_id)).where(
        RecipeVersion.household_id == household_id, Plan.state == 'confirmed', Plan.week_start >= since, Plan.week_start < week_start)))
    for record in db.scalars(select(Round).where(Round.household_id == household_id, Round.week_start >= since, Round.week_start < week_start)):
        recipes |= {item.recipe_id for item in results(db, record).items if item.status == 'rejected'}
    return recipes


def suggest(db, household_id, week_start, seed=0) -> DeckSuggestion:
    needs = week_needs.read(db, household_id)
    pairs, known = facts.current(db, household_id)
    overrides = {row.recipe_id: row for row in db.scalars(select(RecipeOverride).where(
        RecipeOverride.household_id == household_id, RecipeOverride.field == 'servings'))}
    old = avoided(db, household_id, week_start)
    order = {recipe.id: position for position, recipe in enumerate(sorted((recipe for recipe, _ in pairs), key=lambda recipe: str(recipe.id)))}
    shuffled = list(order.values())
    Random(f'{household_id}:{week_start}:{seed}').shuffle(shuffled)
    unscaled = {recipe.id for recipe, version in pairs if effective_base(db, version, overrides) is None}
    used, groups = set(), []
    for dish_type, needed in needs.by_type().items():
        fitting = [(recipe, version) for recipe, version in pairs if dish_type in known[recipe.id].dish_types and recipe.id not in used]
        # Without a serving count a dish cannot be scaled or confirmed, so it never reaches the deck.
        usable = sorted((pair for pair in fitting if pair[0].id not in unscaled),
                        key=lambda pair: (pair[0].id in old, shuffled[order[pair[0].id]]))
        chosen, treats = [], 0
        for pair in usable:
            if len(chosen) == deck_size(needed):
                break
            if dish_type == 'main' and known[pair[0].id].treat:
                if treats == TREAT_MAINS:
                    continue
                treats += 1
            chosen.append(pair)
        used |= {recipe.id for recipe, _ in chosen}
        chosen.sort(key=lambda pair: (pair[1].title, str(pair[0].id)))
        groups.append(DeckGroup(dish_type=dish_type, needed=needed, available=len(usable), without_servings=len(fitting)-len(usable),
                                recipes=cards(db, household_id, chosen)))
    return DeckSuggestion(week_start=week_start, seed=seed, groups=groups)

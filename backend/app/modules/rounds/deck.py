"""Choose the recipes of a vote: enough for the week, familiar favourites first, recent dishes last."""
from datetime import timedelta
from random import Random

from sqlalchemy import select

from app.modules.plans import service as plans
from app.modules.plans.models import Plan, PlannedMeal
from app.modules.recipes import facts
from app.modules.recipes.models import RecipeOverride, RecipeVersion
from app.modules.rounds.models import Round

LOOK_BACK = timedelta(days=28)
TREAT_MAINS = 2


def history(db, household_id, week_start):
    """Recipes cooked or jointly rejected in the last four weeks, and matches that were never cooked.

    Unfinished votes change nothing. The order is never explained, so it does not tell who disliked a dish.
    """
    from app.modules.rounds.service import table
    since = week_start-LOOK_BACK
    cooked = set(db.scalars(select(RecipeVersion.recipe_id).join(PlannedMeal, (PlannedMeal.household_id == RecipeVersion.household_id) & (
        PlannedMeal.recipe_version_id == RecipeVersion.id)).join(Plan, (Plan.household_id == PlannedMeal.household_id) & (Plan.id == PlannedMeal.plan_id)).where(
        RecipeVersion.household_id == household_id, Plan.state == 'confirmed', Plan.week_start >= since, Plan.week_start < week_start)))
    rejected, liked = set(), set()
    for record in db.scalars(select(Round).where(Round.household_id == household_id, Round.week_start >= since, Round.week_start < week_start)):
        current = table(db, record)
        if current.progress().complete:
            rejected |= {recipe_id for recipe_id, choices in current.votes.items() if 'no' in choices.values()}
            liked |= {recipe_id for kind in current.groups for recipe_id in current.found(kind)}
    return cooked | rejected, liked-cooked-rejected


class Library:
    """The recipes a household can vote on. Without a serving count a dish cannot be scaled, so it stays out."""

    def __init__(self, db, household_id):
        self.household_id = household_id
        pairs, self.known = facts.current(db, household_id)
        overrides = {row.recipe_id: row for row in db.scalars(select(RecipeOverride).where(
            RecipeOverride.household_id == household_id, RecipeOverride.field == 'servings'))}
        self.recipes = [recipe for recipe, version in pairs if plans.effective_base(db, version, overrides) is not None]
        self.without_servings = len(pairs)-len(self.recipes)

    def available(self, needed_by_type):
        """Recipes per needed type; one with several types counts once, like in the deck."""
        used, counts = set(), {}
        for dish_type, needed in needed_by_type.items():
            fitting = {recipe.id for recipe in self.recipes if dish_type in self.known[recipe.id].dish_types}-used if needed else set()
            counts[dish_type] = len(fitting)
            used |= fitting
        return counts

    def deal(self, db, week_start, sizes, exclude=()):
        """Return ``(recipe, dish_type)`` in dealing order. The order is stable for a week."""
        old, liked = history(db, self.household_id, week_start)
        order = sorted(self.recipes, key=lambda recipe: str(recipe.id))
        Random(f'{self.household_id}:{week_start}').shuffle(order)
        order.sort(key=lambda recipe: (recipe.id in old, recipe.id not in liked))
        used, dealt = set(exclude), []
        for dish_type, size in sizes.items():
            chosen, treats = 0, 0
            for recipe in order:
                if chosen == size:
                    break
                fact = self.known[recipe.id]
                if recipe.id in used or dish_type not in fact.dish_types:
                    continue
                if dish_type == 'main' and fact.treat:
                    if treats == TREAT_MAINS:
                        continue
                    treats += 1
                used.add(recipe.id)
                dealt.append((recipe, dish_type))
                chosen += 1
        return dealt


def type_for(dish_types, needed_by_type):
    """The type an explicitly chosen recipe is voted on for."""
    return next((kind for kind in dish_types if needed_by_type.get(kind)), next((kind for kind in dish_types if kind in needed_by_type), dish_types[0]))

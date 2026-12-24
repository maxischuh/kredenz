"""Turn a finished vote into a draft week: fitting slots, no repeats, leftovers for lunch."""
from datetime import timedelta
from decimal import Decimal
from math import ceil
from random import Random

from sqlalchemy import select

from app.core.errors import fail
from app.modules.plans import needs as week_needs, service as plans
from app.modules.plans.schemas import DinerInput, FilledPlan, MealInput, PlanCreate, WeekGap
from app.modules.recipes import facts
from app.modules.recipes.models import Recipe, RecipeVersion
from app.modules.recipes.nutrition import decimal_string
from app.modules.rounds.models import RoundRecipe

DAYS = 7
# Monday is 0. Weekends come first because that is when people have time for breakfast and cake.
BREAKFAST_DAYS = (6, 5, 2, 4, 0, 3, 1)
SNACK_DAYS = (0, 3, 5, 1, 4, 2, 6)
DESSERT_DAYS = (5, 2, 0, 4, 6, 1, 3)
SIDE_DAYS = (6, 2, 4, 0, 5, 1, 3)


def blocks(dishes: int, wanted: int) -> list[int]:
    """Cooking days per dish. Too few winners stretch to two days each; the rest stays open."""
    if not dishes:
        return []
    longest = max(2, ceil(DAYS/wanted))
    covered = min(DAYS, dishes*longest)
    return [covered//dishes+(position < covered % dishes) for position in range(dishes)]


def fill(db, context, record, now) -> FilledPlan:
    from app.modules.rounds.service import results, table
    household_id = context.household.id
    outcome = results(db, record)
    if not outcome.progress.complete:
        fail(409, 'ROUND_INCOMPLETE', 'Wait for the remaining votes before filling the week.')
    score = {item.recipe_id: Decimal(item.score or 0) for item in outcome.items if item.status in ('matched', 'manual')}
    pairs = db.execute(select(Recipe, RecipeVersion).join(RoundRecipe, (RoundRecipe.household_id == Recipe.household_id) & (RoundRecipe.recipe_id == Recipe.id)).join(
        RecipeVersion, (RecipeVersion.household_id == RoundRecipe.household_id) & (RecipeVersion.id == RoundRecipe.version_id)).where(
        RoundRecipe.household_id == household_id, RoundRecipe.round_id == record.id, Recipe.id.in_(score), Recipe.archived_at.is_(None)).order_by(Recipe.id)).all()
    known = facts.for_recipes(db, household_id, pairs)
    # A dish fills the place it was voted on for, so the week matches the counts shown in the vote.
    votes = table(db, record)
    voted_for = dict(db.execute(select(RoundRecipe.recipe_id, RoundRecipe.dish_type).where(RoundRecipe.household_id == household_id, RoundRecipe.round_id == record.id)).all())
    base = {recipe.id: plans.effective_base(db, version) for recipe, version in pairs}
    pairs = [pair for pair in pairs if base[pair[0].id] is not None]
    # Equal scores are settled by a stable draw, never by title or import order.
    Random(str(record.id)).shuffle(pairs)
    # An agreed wish comes before better liked cards nobody asked for.
    pairs.sort(key=lambda pair: (pair[0].id not in votes.wished, -score[pair[0].id]))
    needs, used, meals, gaps = week_needs.read(db, household_id), set(), [], []
    people = Decimal(len(needs.members))

    def pick(dish_type, count):
        chosen = [pair for pair in pairs if voted_for[pair[0].id] == dish_type and pair[0].id not in used][:count]
        used.update(recipe.id for recipe, _ in chosen)
        return chosen

    def add(day, slot, pair, portions):
        diners = [DinerInput(membership_id=member, portions=decimal_string(amount)) for member, amount in week_needs.shares(portions, needs.members)]
        if diners:
            meals.append(MealInput(local_date=(record.week_start+timedelta(days=day)).isoformat(), slot=slot, production_key=str(pair[0].id),
                                   recipe_version_id=pair[1].id, diners=diners))

    mains = pick('main', votes.places('main', needs.mains))
    # Dishes that keep their quality get the extra day; indulgent ones move towards the weekend.
    extra = sorted(range(len(mains)), key=lambda index: known[mains[index][0].id].good_leftover is not True)
    length = dict(zip(extra, blocks(len(mains), max(needs.mains, len(mains)) if needs.mains else DAYS)))
    dinners = [mains[index] for index in sorted(range(len(mains)), key=lambda index: known[mains[index][0].id].treat) for _ in range(length[index])]
    cooked = {pair[0].id: day for day, pair in reversed(list(enumerate(dinners)))}

    def leftover(day):
        """The dish of the evening before, or of two evenings before if yesterday's does not keep."""
        if not 0 < day <= len(dinners):
            return None
        latest, earlier = dinners[day-1], dinners[day-2] if day > 1 else None
        keeps = earlier and known[latest[0].id].good_leftover is False and known[earlier[0].id].good_leftover is not False
        return earlier if keeps and cooked[earlier[0].id] == day-2 else latest

    for day in range(DAYS):
        # Mains are cooked for dinner and lunch only uses leftovers, so Monday's lunch stays open.
        # A household that never eats dinner cooks for lunch instead.
        lunch = leftover(day) if needs.dinner else dinners[day] if day < len(dinners) else None
        if lunch:
            add(day, 'lunch', lunch, needs.lunch)
        if day < len(dinners):
            add(day, 'dinner', dinners[day], needs.dinner)
    if needs.mains and len(dinners) < DAYS:
        gaps.append(WeekGap(dish_type='main', missing=DAYS-len(dinners)))
    for dish_type, slot, days, longest, count in (('breakfast', 'breakfast', BREAKFAST_DAYS, 1, needs.breakfasts),
                                                  ('snack', 'snack', SNACK_DAYS, 3, needs.snacks), ('dessert', 'snack', DESSERT_DAYS, 2, needs.desserts),
                                                  ('side', 'dinner', SIDE_DAYS, 1, needs.sides)):
        count = votes.places(dish_type, count)
        chosen = pick(dish_type, count)
        for start, pair in zip(days, chosen):
            # A tray of bars or a cake is shared over a few days instead of being scaled to one plate each.
            span = min(longest, DAYS-start, max(1, int(base[pair[0].id]/people)))
            for day in range(start, start+span):
                add(day, slot, pair, needs.dinner if dish_type == 'side' else people)
        if len(chosen) < count:
            gaps.append(WeekGap(dish_type=dish_type, missing=count-len(chosen)))
    if not meals:
        fail(409, 'NO_MATCHING_RECIPES', 'No agreed recipe fits the week.')
    plan = plans.create(db, context, PlanCreate(week_start=record.week_start.isoformat(), round_id=record.id, meals=meals), now)
    return FilledPlan(plan=plan, gaps=gaps)


def shared_parts(db, plan):
    """Preparation that several dishes of this week have in common."""
    versions = {meal.recipe_version_id for meal in plans.meals_for(db, plan) if meal.recipe_version_id}
    pairs = db.execute(select(Recipe, RecipeVersion).join(RecipeVersion, (RecipeVersion.household_id == Recipe.household_id) & (RecipeVersion.recipe_id == Recipe.id)).where(
        Recipe.household_id == plan.household_id, RecipeVersion.id.in_(versions)).order_by(RecipeVersion.title)).all() if versions else []
    known, titles = facts.for_recipes(db, plan.household_id, pairs), {}
    for recipe, version in pairs:
        for part in known[recipe.id].parts:
            titles.setdefault(part.casefold(), {})[recipe.id] = version.title
    return [{'name': name, 'titles': list(dishes.values())} for name, dishes in sorted(titles.items()) if len(dishes) > 1]

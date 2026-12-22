"""Share reviewed production/consumption instants without importing a solver."""
from collections import defaultdict
from datetime import datetime, timedelta
from sqlalchemy import select
from .models import Plan, PlanTiming


def reviewed_windows(db, household_id, meals):
    plan_ids = {meal.plan_id for meal in meals}
    plans = {row.id: row for row in db.scalars(select(Plan).where(Plan.household_id == household_id, Plan.id.in_(plan_ids)))}
    times, starts = {}, defaultdict(list)
    for row in db.scalars(select(PlanTiming).where(PlanTiming.household_id == household_id, PlanTiming.plan_id.in_(plan_ids))):
        plan = plans[row.plan_id]
        if plan.revision != row.plan_revision:
            continue
        for entry in row.settings['meals']:
            times[entry['meal_id']] = datetime.fromisoformat(entry['at'])
        for entry in row.settings['productions']:
            starts[entry['production_id']].append(datetime.fromisoformat(entry['window']['start']))
    groups = defaultdict(list)
    for meal in meals:
        groups[meal.production_id].append(meal)
    # A current explicit cooking release pins actual chosen preparation instants
    # and fixed stock holds. Reading them does not create or alter reservations.
    from app.modules.planner.cooking_models import CookingRelease
    from app.modules.planner.cooking import digest as cooking_digest
    from app.modules.accounts.models import Household
    household = db.get(Household,household_id)
    current_digest = cooking_digest(db,household)
    approved_starts = defaultdict(list)
    for release in db.scalars(select(CookingRelease).where(CookingRelease.household_id == household_id,
                              CookingRelease.plan_id.in_(plan_ids),CookingRelease.input_digest == current_digest)):
        for step in release.schedule_snapshot['steps']:
            approved_starts[step['production_id']].append(datetime.fromisoformat(step['start']))
    result = {}
    for id, entries in groups.items():
        if str(id) not in starts or any(str(meal.id) not in times for meal in entries):
            continue
        at = [times[str(meal.id)] for meal in entries]
        earliest = min(approved_starts.get(str(id),starts[str(id)]))
        if earliest <= min(at):
            result[id] = earliest, max(at)+timedelta(microseconds=1)
    return result

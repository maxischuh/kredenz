"""Reviewed kitchen inputs and a read-only chronological workflow adapter."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, localcontext
import hashlib
import json
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, func
from app.core.errors import fail
from app.modules.accounts.models import Membership
from app.modules.inventory.service import revision, scoped, touch
from app.modules.plans import service as plans
from app.modules.recipes.models import RecipeVersion
from app.modules.recipes.nutrition import decimal_string
from app.modules.shopping.engine import input_digest as shopping_digest
from . import cooking_models as m, cooking_schemas as s, schedule as scheduler

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
MINUTE_US = 60_000_000


def microseconds(value):
    delta = value-EPOCH
    return (delta.days*86400+delta.seconds)*1_000_000+delta.microseconds


def lower_tick(value):
    return -(-microseconds(value)//MINUTE_US)


def upper_tick(value):
    return microseconds(value)//MINUTE_US


def windows(rows):
    result = []
    for row in rows:
        parsed = s.TimeWindow.model_validate(row)
        start, end = lower_tick(parsed.start), upper_tick(parsed.end)
        if start < end:
            result.append(scheduler.Window(start, end))
    return tuple(result)


def resource_view(row):
    return s.ResourceView(id=row.id, revision=row.revision, name=row.name, capacity=row.capacity, windows=row.windows)


def cook_view(row):
    return s.CookView(id=row.id, revision=row.revision, name=row.name, membership_id=row.membership_id,
                      guest_key=row.guest_key, windows=row.windows)


def kitchen(db, household_id):
    return s.KitchenView(resources=[resource_view(row) for row in db.scalars(select(m.KitchenResource).where(m.KitchenResource.household_id == household_id).order_by(m.KitchenResource.id))],
                         cooks=[cook_view(row) for row in db.scalars(select(m.CookAvailability).where(m.CookAvailability.household_id == household_id).order_by(m.CookAvailability.id))],
                         storages=[storage_view(row) for row in db.scalars(select(m.KitchenStorage).where(m.KitchenStorage.household_id == household_id).order_by(m.KitchenStorage.id))],
                         allergens=[s.AllergenView(id=row.id, revision=row.revision, name=row.name) for row in db.scalars(select(m.KitchenAllergen).where(m.KitchenAllergen.household_id == household_id).order_by(m.KitchenAllergen.id))])


def save_resource(db, household_id, body, now, id=None):
    row = scoped(db, m.KitchenResource, household_id, id) if id else None
    if row:
        revision(row, body.expected_revision)
    else:
        row = m.KitchenResource(household_id=household_id, updated_at=now)
        db.add(row)
    row.name, row.capacity = body.name, body.capacity
    row.windows = None if body.windows is None else [value.model_dump(mode='json') for value in body.windows]
    if id:
        touch(row, now)
    db.flush()
    return resource_view(row)


def save_cook(db, household_id, body, now, id=None):
    row = scoped(db, m.CookAvailability, household_id, id) if id else None
    if row:
        revision(row, body.expected_revision)
        if (row.membership_id, row.guest_key) != (body.membership_id, body.guest_key):
            fail(422, 'COOK_IDENTITY_IMMUTABLE', 'Update availability without replacing the cook identity.')
    if body.membership_id:
        member = scoped(db, Membership, household_id, body.membership_id)
        if member.left_at:
            fail(422, 'COOK_INACTIVE', 'Choose an active household member.')
    if row is None:
        row = m.CookAvailability(household_id=household_id, membership_id=body.membership_id, guest_key=body.guest_key, updated_at=now)
        db.add(row)
    row.name = body.name
    row.windows = [value.model_dump(mode='json') for value in body.windows]
    if id:
        touch(row, now)
    db.flush()
    return cook_view(row)


def workflow(db, household_id, version_id):
    scoped(db, RecipeVersion, household_id, version_id)
    return db.scalar(select(m.RecipeWorkflow).where(m.RecipeWorkflow.household_id == household_id, m.RecipeWorkflow.recipe_version_id == version_id))


def workflow_view(db, row):
    if row is None:
        return None
    return s.WorkflowView(needs_review=not row.reviewed or row.source_digest != workflow_basis(db,row.household_id,row.recipe_version_id), recipe_version_id=row.recipe_version_id, revision=row.revision, expected_revision=row.revision,
                          batch_servings=decimal_string(row.batch_servings), reviewed=row.reviewed, rule_source=row.rule_source,
                          cuisines=row.cuisines, allergens=row.allergens, allergens_reviewed=row.allergens_reviewed, steps=row.steps)


def component_workflow(db, household_id, version_id):
    from app.modules.inventory.models import ComponentVersion
    scoped(db, ComponentVersion, household_id, version_id)
    return db.scalar(select(m.ComponentWorkflow).where(m.ComponentWorkflow.household_id == household_id, m.ComponentWorkflow.component_version_id == version_id))


def component_basis(db, household_id, version_id):
    """Digest of the immutable component definition a reviewed workflow was written for."""
    from app.modules.inventory.models import ComponentInput, ComponentVersion
    version = db.get(ComponentVersion, version_id)
    parts = [('component_version', str(version_id), decimal_string(version.output_quantity), version.unit, version.preparation_variant),
             ('inputs', sorted((str(id), revision) for id, revision in db.execute(select(ComponentInput.id, ComponentInput.revision).where(
                 ComponentInput.household_id == household_id, ComponentInput.component_version_id == version_id))))]
    return hashlib.sha256(json.dumps(parts, separators=(',', ':')).encode()).hexdigest()


def component_workflow_view(db, row):
    if row is None:
        return None
    from app.modules.inventory.models import ComponentVersion
    version = db.get(ComponentVersion, row.component_version_id)
    return s.ComponentWorkflowView(needs_review=not row.reviewed or row.source_digest != component_basis(db, row.household_id, row.component_version_id),
        component_version_id=row.component_version_id, revision=row.revision, expected_revision=row.revision, reviewed=row.reviewed,
        rule_source=row.rule_source, prepared_step=row.prepared_step, deadline_policy=row.deadline_policy, use_by_minutes=row.use_by_minutes,
        storage_not_required_confirmed=row.storage_not_required_confirmed, steps=row.steps,
        output_quantity=decimal_string(version.output_quantity), unit=version.unit)


def save_component_workflow(db, household_id, version_id, body, now):
    row = component_workflow(db, household_id, version_id)
    revision(row, body.expected_revision)
    resource_ids = {use.resource_id for step in body.steps for use in step.resources}
    for id in resource_ids:
        scoped(db, m.KitchenResource, household_id, id)
    from .schedule import Step, schedule
    candidate = tuple(Step(step.key, 'review', step.duration_minutes, tuple(step.predecessors), (), 0, 0, 10_000_000) for step in body.steps)
    if any(item.code == 'CYCLE' for item in schedule(candidate, (), (), search_limit=100000).conflicts):
        fail(422, 'CYCLE', 'Remove the dependency cycle before saving the workflow.')
    basis = component_basis(db, household_id, version_id)  # before adding a partial row (autoflush)
    if row is None:
        row = m.ComponentWorkflow(household_id=household_id, component_version_id=version_id, updated_at=now, source_digest=basis,
                                  reviewed=body.reviewed, rule_source=body.rule_source, prepared_step=body.prepared_step,
                                  deadline_policy=body.deadline_policy, use_by_minutes=body.use_by_minutes,
                                  storage_not_required_confirmed=body.storage_not_required_confirmed,
                                  steps=[step.model_dump(mode='json') for step in body.steps])
        db.add(row)
    else:
        touch(row, now)
    row.source_digest = basis
    for key in ('reviewed', 'rule_source', 'prepared_step', 'deadline_policy', 'use_by_minutes', 'storage_not_required_confirmed'):
        setattr(row, key, getattr(body, key))
    row.steps = [step.model_dump(mode='json') for step in body.steps]
    db.flush()
    return component_workflow_view(db, row)


def save_workflow(db, household_id, version_id, body, now):
    row = workflow(db, household_id, version_id)
    revision(row, body.expected_revision)
    source_digest = workflow_basis(db, household_id, version_id)
    resource_ids = {use.resource_id for step in body.steps for use in step.resources}
    for id in resource_ids:
        scoped(db, m.KitchenResource, household_id, id)
    for id in body.allergens:
        scoped(db, m.KitchenAllergen, household_id, id)
    # Reject cycles before replacing an existing reviewed workflow.
    from .schedule import Step, schedule
    candidate = tuple(Step(step.key, 'review', step.duration_minutes, tuple(step.predecessors), (), 0, 0, 10_000_000) for step in body.steps)
    checked = schedule(candidate, (), (), search_limit=100000)
    if any(item.code == 'CYCLE' for item in checked.conflicts):
        fail(422, 'CYCLE', 'Remove the dependency cycle before saving the workflow.')
    if row is None:
        row = m.RecipeWorkflow(household_id=household_id, recipe_version_id=version_id, updated_at=now)
        db.add(row)
    else:
        touch(row, now)
    for key in ('batch_servings','reviewed','rule_source','cuisines','allergens','allergens_reviewed'):
        setattr(row, key, Decimal(body.batch_servings) if key == 'batch_servings' else [str(id) for id in body.allergens] if key == 'allergens' else getattr(body, key))
    row.source_digest = source_digest
    row.steps = [step.model_dump(mode='json') for step in body.steps]
    db.flush()
    db.execute(delete(m.WorkflowResource).where(m.WorkflowResource.household_id == household_id, m.WorkflowResource.workflow_id == row.id))
    for id in sorted(resource_ids):
        db.add(m.WorkflowResource(household_id=household_id, workflow_id=row.id, resource_id=id, updated_at=now))
    db.flush()
    return workflow_view(db,row)


def timing(db, household_id, plan_id):
    return db.scalar(select(m.PlanTiming).where(m.PlanTiming.household_id == household_id, m.PlanTiming.plan_id == plan_id))


def timing_view(row, plan):
    return s.TimingView(revision=row.revision if row else 0, plan_revision=row.plan_revision if row else plan.revision,
                        productions=row.settings['productions'] if row else [], meals=row.settings['meals'] if row else [],
                        handling=row.settings.get('handling', []) if row else [], search_limit=row.settings['search_limit'] if row else 10000,
                        solver=row.settings.get('solver', 'reference') if row else 'reference',
                        solver_time_limit_seconds=row.settings.get('solver_time_limit_seconds', 5) if row else 5)


def save_timing(db, context, plan_id, body, now):
    plan = plans.get_plan(db, context.household.id, plan_id)
    revision(plan, body.expected_plan_revision)
    if plan.state == 'superseded':
        fail(409, 'PLAN_SUPERSEDED', 'Choose a current plan before scheduling.')
    row = timing(db, context.household.id, plan_id)
    revision(row, body.expected_revision)
    meals = plans.meals_for(db, plan)
    production_ids = {meal.production_id for meal in meals}
    meal_ids = {meal.id for meal in meals}
    if any(value.production_id not in production_ids for value in (*body.productions, *body.handling)) or any(value.meal_id not in meal_ids for value in body.meals):
        fail(404, 'NOT_FOUND', 'The meal or production is not part of this household plan.')
    production_by_meal = {meal.id:meal.production_id for meal in meals}
    for handling in body.handling:
        if any(id not in production_by_meal or production_by_meal[id] != handling.production_id for id in handling.meal_ready_steps):
            fail(404,'NOT_FOUND','A readiness milestone must refer to a meal of this production and plan.')
        if handling.storage_id:
            scoped(db, m.KitchenStorage, context.household.id, handling.storage_id)
        for action in handling.storage_actions:
            scoped(db,m.KitchenStorage,context.household.id,action.storage_id)
    dates = {meal.id: meal.local_date for meal in meals}
    if any(value.at.astimezone(ZoneInfo(context.household.timezone)).date() != dates[value.meal_id] for value in body.meals):
        fail(422, 'CONSUMPTION_DATE', 'Consumption must occur on the meal date in the household timezone.')
    if row is None:
        row = m.PlanTiming(household_id=context.household.id, plan_id=plan_id, updated_at=now)
        db.add(row)
    else:
        touch(row, now)
    row.plan_revision = plan.revision
    row.settings = body.model_dump(mode='json', exclude={'expected_revision','expected_plan_revision'})
    db.flush()
    return timing_view(row, plan)


def digest(db, household):
    values = [('cooking_version', 'component-workflows-1'), ('production_inputs', shopping_digest(db, household))]
    for model in (m.KitchenResource, m.CookAvailability, m.RecipeWorkflow, m.ComponentWorkflow, m.PlanTiming, m.KitchenStorage, m.KitchenAllergen, m.DinerRequirement, Membership):
        values.append((model.__tablename__, sorted((str(id), revision) for id, revision in db.execute(select(model.id, model.revision).where(model.household_id == household.id)))))
    return hashlib.sha256(json.dumps(values, separators=(',', ':')).encode()).hexdigest()


@dataclass
class ComponentJob:
    key: str
    version_id: UUID
    workflow: object
    batches: int
    capacity: Decimal
    consumers: tuple
    times: tuple
    subject: UUID


def plan_component_jobs(db, context, proposed, groups, meal_times, now, steps, step_metadata, issue, pins=None):
    """Schedule reviewed component preparation for residual stock demand, once for every consumer.

    A batch always runs the complete reviewed workflow and every consuming
    production waits for the prepared step, so a component is never used
    before it exists. Components without a current reviewed workflow stay
    explicit conflicts rather than invented operations.
    """
    from fastapi import HTTPException
    from math import ceil
    from app.modules.inventory.models import ComponentVersion
    from app.modules.shopping import engine
    from . import batches as batch_domain
    try:
        pre = engine.calculate(db, context.household, proposed)
    except HTTPException as error:
        if error.status_code != 409:
            raise
        return []
    jobs, prepared_ids = [], defaultdict(list)
    for summary in pre.components:
        residual = Decimal(summary.residual_qty)
        consumers = tuple(UUID(str(id)) for id in summary.production_ids if UUID(str(id)) in groups)
        if residual <= 0 or not consumers:
            continue
        version = db.get(ComponentVersion, summary.component_version_id)
        row = component_workflow(db, context.household.id, version.id)
        if row is None or not row.reviewed or row.source_digest != component_basis(db, context.household.id, version.id):
            issue('NEEDS_REVIEW', consumers[0], 'COMPONENT_WORKFLOW_UNREVIEWED', version.id)
            continue
        meals = [meal for id in consumers for meal in groups[id]]
        times = tuple(meal_times[meal.id] for meal in meals if meal.id in meal_times)
        if len(times) != len(meals):
            continue
        count = ceil(residual/version.output_quantity)
        if count*len(row.steps)+len(steps) > 2000:
            issue('SEARCH_LIMIT', consumers[0], 'WORKFLOW_SIZE_LIMIT')
            continue
        templates = {step.key: step for step in (s.WorkflowStep.model_validate(raw) for raw in row.steps)}
        earliest = min(times)
        try:
            deadlines, selected = batch_domain.readiness({key: tuple(step.predecessors) for key, step in templates.items()},
                (batch_domain.Share('component', earliest, Decimal(1)),), {}, row.prepared_step, earliest,
                frozenset(key for key, step in templates.items() if step.kind == 'storage'))
        except ValueError:
            issue('NEEDS_REVIEW', consumers[0], 'READINESS_STEP_MISSING', version.id)
            continue
        job = ComponentJob(summary.batch_key, version.id, row, count, count*version.output_quantity, consumers, times, consumers[0])
        for number in range(count):
            prefix = f'component:{summary.batch_key}:{number}:'
            for key, template in templates.items():
                if key not in selected:
                    continue
                id = prefix+key
                step_metadata[id] = template
                start, end = lower_tick(now), upper_tick(deadlines[key])
                if id in (pins or {}):
                    start, end = pins[id]
                if start > end:
                    issue('TIME_WINDOW', consumers[0], 'SCHEDULE_IN_PAST' if end < lower_tick(now) else 'COOKING_AFTER_CONSUMPTION', key)
                    continue
                steps.append(scheduler.Step(id, 'component:'+str(summary.batch_key), template.duration_minutes,
                             tuple(prefix+previous for previous in template.predecessors),
                             tuple(scheduler.ResourceUse(str(use.resource_id), use.units) for use in template.resources),
                             template.active_cooks, start, end, template.output))
            if row.prepared_step in selected:
                for consumer in consumers:
                    prepared_ids[consumer].append(prefix+row.prepared_step)
        jobs.append(job)
    from dataclasses import replace
    for index, step in enumerate(steps):
        waits = prepared_ids.get(UUID(step.production_id)) if not step.production_id.startswith('component:') else None
        if waits and not step.predecessors:
            steps[index] = replace(step, predecessors=tuple(waits))
    return jobs


def component_conflicts(db, jobs, placements, issue):
    """Validate reviewed shelf life and storage review of scheduled component output."""
    from . import safety
    for job in jobs:
        workflow = job.workflow
        if not workflow.storage_not_required_confirmed:
            issue('NEEDS_REVIEW', job.subject, 'COMPONENT_STORAGE_UNREVIEWED', job.version_id)
        prefix = f'component:{job.key}:'
        ends = [row.end for row in placements if row.id.startswith(prefix) and row.id[len(prefix):].split(':', 1)[1] == workflow.prepared_step]
        if len(ends) != job.batches:
            issue('NEEDS_REVIEW', job.subject, 'COMPONENT_PREPARATION_MISSING', job.version_id)
            continue
        ready = max(ends)
        use_by = min(ends)+timedelta(minutes=workflow.use_by_minutes) if workflow.deadline_policy == 'exclusive' else None
        history = safety.History(str(job.version_id), ready, workflow.deadline_policy, use_by, workflow.rule_source,
                                 workflow.storage_not_required_confirmed, prepared_at=min(ends))
        consumptions = tuple(safety.Consumption(f'{job.key}:{index}', at, (history.id,)) for index, at in enumerate(sorted(set(job.times))))
        for conflict in safety.validate((history,), consumptions):
            if conflict.reason == 'STORAGE_UNCONFIRMED':
                continue
            issue(conflict.code, job.subject, conflict.reason, job.version_id)


def calculate(db, context, plan_id, local_date=None, *, now, with_calculation=False):
    """Schedule reviewed explicit production batches; no stock or approval writes."""
    plan = plans.get_plan(db, context.household.id, plan_id)
    saved = timing(db, context.household.id, plan_id)
    configured = timing_view(saved, plan)
    conflicts, calculated, storage_allocations = [], None, []

    def issue(code, subject='', reason='', resource=''):
        conflicts.append(s.CookingConflict(code=code, subject_id=str(subject), resource_id=str(resource), reason=reason))

    if plan.state == 'superseded':
        issue('PLAN_SUPERSEDED', plan.id, 'PLAN_SUPERSEDED')
    if saved is None or saved.plan_revision != plan.revision:
        issue('NEEDS_REVIEW', plan.id, 'TIMING_MISSING' if saved is None else 'TIMING_STALE')
    own = plans.meals_for(db, plan)
    plan_weeks = {id: week for id, week in db.execute(select(plans.Plan.id, plans.Plan.week_start).where(plans.Plan.household_id == context.household.id))}
    external = [meal for meal in plans.active_confirmed_meals(db, context.household.id) if plan_weeks[meal.plan_id] != plan.week_start]
    from .actual import is_frozen, remaining_meals
    from .actual_models import FinishedFood
    from .actual_schemas import FoodHistory
    all_meals = (*own,*external)
    quantities = {meal.id:sum((diner.portions for diner in plans.diners_for(db,meal)),Decimal(0)) for meal in all_meals}
    fulfillment = remaining_meals(db,context.household,all_meals,quantities)
    remaining = {meal.id:fulfillment.remaining[str(meal.event_id)] for meal in all_meals}
    # Planned frozen food is not cooked again, but a timeline relying on it is
    # not certified before its actual thaw is recorded.
    for row in fulfillment.allocations:
        if is_frozen(FoodHistory.model_validate(db.get(FinishedFood,UUID(row.lot_id)).history)):
            issue('NEEDS_REVIEW',row.lot_id,'INPUT_NOT_THAWED')
    groups = defaultdict(list)
    own_production_ids = {row.production_id for row in own}
    for meal in all_meals:
        if remaining[meal.id]:
            groups[meal.production_id].append(meal)
    production_windows = {row.production_id: row.window for row in configured.productions}
    step_windows = {row.production_id:dict(row.step_windows) for row in configured.productions}
    meal_times = {row.meal_id: row.at for row in configured.meals}
    # Schedule all other current production jointly. Separate accepted weeks
    # cannot silently double-book an appliance, cook or cold-storage capacity.
    handling = {row.production_id: row for row in configured.handling}
    for other_id in sorted({meal.plan_id for meal in external}):
        other_plan = db.get(plans.Plan, other_id)
        other = timing(db, context.household.id, other_id)
        if other is None or other.plan_revision != other_plan.revision:
            issue('NEEDS_REVIEW', other_id, 'EXTERNAL_TIMING_UNREVIEWED')
            continue
        reviewed = timing_view(other, other_plan)
        meal_times.update({row.meal_id: row.at for row in reviewed.meals})
        for entry in reviewed.productions:
            overrides = step_windows.setdefault(entry.production_id,{})
            for key,window in entry.step_windows.items():
                previous = overrides.get(key)
                if previous is None:
                    overrides[key] = window
                else:
                    start,end = max(previous.start,window.start),min(previous.end,window.end)
                    if start >= end:
                        issue('TIME_WINDOW',entry.production_id,'SHARED_STEP_WINDOW_CONFLICT',key)
                    else:
                        overrides[key] = s.TimeWindow(start=start,end=end)
            prior = production_windows.get(entry.production_id)
            if prior is None:
                production_windows[entry.production_id] = entry.window
            else:
                start, end = max(prior.start,entry.window.start),min(prior.end,entry.window.end)
                if start >= end:
                    issue('TIME_WINDOW',entry.production_id,'SHARED_PRODUCTION_WINDOW_CONFLICT')
                else:
                    production_windows[entry.production_id] = s.TimeWindow(start=start,end=end)
        for entry in reviewed.handling:
            prior = handling.get(entry.production_id)
            if prior is not None:
                if prior.model_dump(exclude={'meal_ready_steps'}) != entry.model_dump(exclude={'meal_ready_steps'}):
                    issue('NEEDS_REVIEW',entry.production_id,'SHARED_PRODUCTION_HANDLING_CONFLICT')
                ready = dict(prior.meal_ready_steps)
                for id,key in entry.meal_ready_steps.items():
                    if id in ready and ready[id] != key:
                        issue('NEEDS_REVIEW',entry.production_id,'SHARED_READINESS_CONFLICT',id)
                    ready[id] = key
                entry = entry.model_copy(update={'meal_ready_steps':ready})
            handling[entry.production_id] = entry
    configured = configured.model_copy(update={'handling':list(handling.values())})
    definitions, step_metadata, steps = kitchen(db, context.household.id), {}, []
    committed = current_release(db, context.household, plan.id, now)
    pins = {row['id']: (lower_tick(datetime.fromisoformat(row['start'])), upper_tick(datetime.fromisoformat(row['end'])))
            for row in committed.schedule_snapshot['steps']} if committed else {}
    resources = tuple(scheduler.Resource(str(row.id), row.capacity, None if row.windows is None else windows([value.model_dump() for value in row.windows])) for row in definitions.resources)
    active_members = set(db.scalars(select(Membership.id).where(Membership.household_id == context.household.id, Membership.left_at.is_(None))))
    cooks = tuple(scheduler.Cook(str(row.id), windows([value.model_dump() for value in row.windows])) for row in definitions.cooks if row.membership_id is None or row.membership_id in active_members)
    from . import batches as batch_domain, storage as storage_domain, safety
    production_batches, storage_plans = {}, []
    with localcontext() as precision:
        precision.prec = 40
        for production_id, meals in sorted(groups.items()):
            demand = sum((remaining[meal.id] for meal in meals),Decimal(0))
            if demand == 0:
                continue
            production = scoped(db, plans.Production, context.household.id, production_id)
            if production.recipe_version_id is None:
                issue('NEEDS_REVIEW', production_id, 'MANUAL_WORKFLOW_UNKNOWN')
                continue
            recipe = workflow(db, context.household.id, production.recipe_version_id)
            if recipe is None or not recipe.reviewed:
                issue('NEEDS_REVIEW', production_id, 'WORKFLOW_UNREVIEWED')
                continue
            window = production_windows.get(production_id)
            if window is None:
                issue('NEEDS_REVIEW', production_id, 'PRODUCTION_WINDOW_MISSING')
                continue
            times = [meal_times[meal.id] for meal in meals if meal.id in meal_times]
            for meal in meals:
                if meal.id not in meal_times:
                    issue('NEEDS_REVIEW', meal.id, 'CONSUMPTION_TIME_MISSING')
            if len(times) != len(meals):
                continue
            meal_demands = tuple(batch_domain.MealDemand(str(meal.id),meal_times[meal.id],
                                 remaining[meal.id]) for meal in meals)
            try:
                batches = batch_domain.allocate(meal_demands,recipe.batch_servings)
            except ValueError:
                issue('SEARCH_LIMIT',production_id,'WORKFLOW_SIZE_LIMIT')
                continue
            production_batches[production_id] = batches
            if len(batches)*len(recipe.steps)+len(steps) > 2000:
                issue('SEARCH_LIMIT', production_id, 'WORKFLOW_SIZE_LIMIT')
                continue
            templates = {row.key:row for row in (s.WorkflowStep.model_validate(raw) for raw in recipe.steps)}
            if any(key not in templates for key in step_windows.get(production_id,{})):
                issue('NEEDS_REVIEW',production_id,'STEP_WINDOW_UNKNOWN')
            policy = handling.get(production_id)
            for batch in batches:
                prefix = str(production_id)+':'+str(batch.number)+':'
                try:
                    deadlines,selected = batch_domain.readiness({key:tuple(row.predecessors) for key,row in templates.items()},
                        batch.shares,{str(id):key for id,key in policy.meal_ready_steps.items()} if policy else {},
                        policy.prepared_step if policy else None,window.end,
                        frozenset(key for key,row in templates.items() if row.kind == 'storage'))
                except ValueError:
                    issue('NEEDS_REVIEW',production_id,'READINESS_STEP_MISSING')
                    continue
                for key,template in templates.items():
                    if key not in selected:
                        continue
                    id = prefix+key
                    step_metadata[id] = template
                    start,end = window.start,deadlines[key]
                    if policy is not None and key == policy.cooled_step and policy.cooling_latest_at is not None:
                        end = min(end,policy.cooling_latest_at)
                    override = step_windows.get(production_id,{}).get(key)
                    if override:
                        start,end = max(start,override.start),min(end,override.end)
                    start,end = max(lower_tick(start),lower_tick(now)),upper_tick(end)
                    if id in pins:
                        start,end = pins[id]
                    if start > end:
                        issue('TIME_WINDOW', production_id, 'SCHEDULE_IN_PAST' if end < lower_tick(now) else 'COOKING_AFTER_CONSUMPTION',key)
                        continue
                    steps.append(scheduler.Step(id,str(production_id),template.duration_minutes,
                                 tuple(prefix+previous for previous in template.predecessors),
                                 tuple(scheduler.ResourceUse(str(use.resource_id),use.units) for use in template.resources),
                                 template.active_cooks,start,end,template.output))
                if policy is not None and (policy.storage_actions or policy.storage_id):
                    phases = None
                    if policy.storage_actions:
                        phases = storage_domain.Phases(policy.prepared_step,frozenset(templates),tuple(storage_domain.Action(str(action.storage_id),Decimal(action.quantity),
                            action.unit,action.state,action.start_step,action.start_boundary,action.end_step,action.end_boundary,action.quantity_mode)
                            for action in policy.storage_actions),policy.cooled_step,policy.frozen_step,policy.thawed_step,
                            policy.cooling_latest_at,policy.cooling_not_required_confirmed)
                    legacy = (str(policy.storage_id),Decimal(policy.storage_quantity),policy.storage_unit,policy.storage_state) if policy.storage_id else None
                    storage_plans.append(storage_domain.Plan(prefix[:-1],batch,recipe.batch_servings,policy.prepared_step,phases,legacy))
    spaces = tuple(safety.Storage(str(row.id),Decimal(row.capacity) if row.capacity is not None else None,row.unit,row.confirmed,
                   tuple(row.states),row.capabilities_confirmed,row.capabilities_rule_source) for row in definitions.storages)
    from . import placements as actual_placements,actual_storage,placement_schedule
    from .service import read_inputs
    from app.modules.shopping import engine
    facts,physical_problems = actual_placements.physical_facts(db,context.household.id)
    for problem in physical_problems:
        issue(problem.code,problem.subject_id,problem.reason,problem.related_id)
    inputs = read_inputs(db,context.household.id,plan)
    proposed = engine.ProposedProduction(tuple([*inputs.external,*inputs.own]),inputs.productions,inputs.diners,
                                         frozenset(set(inputs.groups)-inputs.external_ids))
    component_jobs = plan_component_jobs(db,context,proposed,groups,meal_times,now,steps,step_metadata,issue,pins)
    horizon = max([now+timedelta(microseconds=1),*meal_times.values(),*(window.end for window in production_windows.values())])+timedelta(microseconds=1)
    occupancy = placement_schedule.Occupancy(db,context.household,facts,fulfillment,all_meals,meal_times,production_batches,
        handling,proposed,now,horizon,configured.search_limit) if facts else None
    baseline_actual = actual_storage.project(facts,occupancy.food_uses if occupancy else (),now=now,start=now,end=horizon)
    for problem in (*baseline_actual.conflicts,*safety.validate((),(),spaces,baseline_actual.holds)):
        issue(problem.code,problem.subject_id,problem.reason,problem.related_id)
    actual_holds = baseline_actual.holds
    def milestones(rows):
        return {row.step_id:storage_domain.Milestone(EPOCH+timedelta(minutes=row.start),EPOCH+timedelta(minutes=row.end)) for row in rows}
    def storage_checked(rows):
        proposed_times = milestones(rows)
        planned_holds,failed = storage_domain.preview(tuple(storage_plans),proposed_times,spaces)
        dynamic = {'STORAGE_HISTORY_GAP','STORAGE_ACTION_OVERLAP','FREEZER_SPACE_UNCONFIRMED','THAWING_SPACE_UNCONFIRMED'}
        failures = {row for row in failed if row.code in ('EQUIPMENT','TIME_WINDOW','SEARCH_LIMIT') or row.reason in dynamic}
        if occupancy:
            physical,_ = occupancy.project(proposed_times)
            failures.update(physical.conflicts)
            failures.update(safety.validate((),(),spaces,(*planned_holds,*physical.holds)))
        return tuple(scheduler.ScheduleConflict(row.code,row.subject_id,row.related_id,row.reason) for row in sorted(failures))
    validation = storage_checked if storage_plans or occupancy else None
    events = tuple(sorted({lower_tick(value+timedelta(microseconds=1)) for value in meal_times.values()})) if storage_plans or occupancy else ()
    if len(events) > 20000:
        issue('SEARCH_LIMIT',plan.id,'SCHEDULING_EVENT_LIMIT')
    found, solver_status = None, 'NOT_RUN'
    if not conflicts:
        if configured.solver == 'cp_sat':
            from .cp_sat import schedule as cp_schedule
            try:
                solved = cp_schedule(tuple(steps), resources, cooks, time_limit_seconds=configured.solver_time_limit_seconds,validate=validation)
            except RuntimeError as error:
                if isinstance(error.__cause__, ImportError):
                    fail(422, 'SOLVER_UNAVAILABLE', 'Install the optional solver extra or choose the reference scheduler.')
                raise
            found, solver_status = solved.schedule, solved.status
        else:
            found = scheduler.schedule(tuple(steps), resources, cooks, search_limit=configured.search_limit,event_starts=events,validate=validation)
            solver_status = 'FEASIBLE' if found.placements else 'EMPTY' if not found.conflicts else 'CONFLICT' if found.search_complete else 'LIMIT'
    if found:
        for conflict in found.conflicts:
            issue(conflict.code, conflict.step_id, conflict.reason or conflict.code, conflict.resource_id)
    placements = [s.ScheduledStep(id=row.step_id, production_id=None if row.production_id.startswith('component:') else UUID(row.production_id),
                  component_version_id=next((job.version_id for job in component_jobs if row.production_id == 'component:'+str(job.key)), None), label=step_metadata[row.step_id].label,
                  kind=step_metadata[row.step_id].kind, start=EPOCH+timedelta(minutes=row.start), end=EPOCH+timedelta(minutes=row.end),
                  cook_ids=list(row.cook_ids), resources=step_metadata[row.step_id].resources, output=step_metadata[row.step_id].output)
                  for row in found.placements] if found else []
    physical_calculated = None
    if placements and occupancy:
        physical,physical_calculated = occupancy.project({row.id:storage_domain.Milestone(row.start,row.end) for row in placements})
        actual_holds = physical.holds
        for problem in physical.conflicts:
            issue(problem.code,problem.subject_id,problem.reason,problem.related_id)
    if placements and not conflicts:
        from . import release
        from app.modules.shopping import engine
        from .service import read_inputs
        inputs = read_inputs(db, context.household.id, plan)
        proposed = engine.ProposedProduction(tuple([*inputs.external,*inputs.own]), inputs.productions, inputs.diners,
                                             frozenset(set(inputs.groups)-inputs.external_ids))
        consumption_windows = {}
        for production_id, meals in groups.items():
            at = [meal_times[meal.id] for meal in meals if meal.id in meal_times]
            preparation = [row.start for row in placements if row.production_id == production_id]
            if at and preparation:
                consumption_windows[production_id] = (min(preparation),max(at)+timedelta(microseconds=1))
        from fastapi import HTTPException
        try:
            calculated = physical_calculated or engine.calculate(db, context.household, proposed, consumption_windows=consumption_windows)
        except HTTPException as error:
            if error.status_code != 409:
                raise
            reason = error.detail.get('params',{}).get('reason','STOCK_RESERVATION_REVIEW')
            issue('EXPIRY' if reason == 'LOT_EXPIRES_BEFORE_CONSUMPTION' else error.detail['code'], plan.id, reason)
            calculated = None
        safety_conflicts,holds = release.validate(db,context.household.id,groups,meal_times,configured,placements,calculated,production_batches,extra_holds=actual_holds,
                                                  component_capacity={str(job.version_id):job.capacity for job in component_jobs})
        conflicts.extend(safety_conflicts)
        component_conflicts(db,component_jobs,placements,issue)
        from fractions import Fraction
        from decimal import ROUND_CEILING
        for hold in holds:
            parts = hold.id.split(':')
            if UUID(parts[0]) not in own_production_ids:
                continue
            exact = Fraction(hold.quantity)
            with localcontext() as precision:
                precision.prec,precision.rounding = 40,ROUND_CEILING
                quantity = Decimal(exact.numerator)/Decimal(exact.denominator)
            storage_allocations.append(s.StorageAllocationView(production_id=parts[0],batch_number=int(parts[1]),storage_id=hold.storage_id,
                state=hold.state,start=hold.start,end=hold.end,quantity=decimal_string(quantity),quantity_approximate=Fraction(quantity) != exact,unit=hold.unit))
    actual_storage_allocations = []
    from fractions import Fraction
    from decimal import ROUND_CEILING
    for hold in actual_holds:
        exact = Fraction(hold.quantity)
        with localcontext() as precision:
            precision.prec,precision.rounding = 40,ROUND_CEILING
            quantity = Decimal(exact.numerator)/Decimal(exact.denominator)
        actual_storage_allocations.append(s.ActualStorageAllocationView(output_id=hold.id.split(':')[1],storage_id=hold.storage_id,
            state=hold.state,start=hold.start,end=hold.end,quantity=decimal_string(quantity),quantity_approximate=Fraction(quantity) != exact,unit=hold.unit))
    own_components = {job.version_id for job in component_jobs if own_production_ids & set(job.consumers)}
    placements = [row for row in placements if row.production_id in own_production_ids or (row.production_id is None and row.component_version_id in own_components)]
    can_approve = bool(placements) and not conflicts and plan.state == 'confirmed'
    if placements and plan.state != 'confirmed':
        issue('NEEDS_REVIEW', plan.id, 'CONFIRM_WEEK_BEFORE_RELEASE')
    conflicts = list({(row.code,row.subject_id,row.resource_id,row.reason):row for row in conflicts}.values())
    timeline_digest = schedule_digest(placements) if placements else None
    elapsed_minutes = int((max(row.end for row in placements)-min(row.start for row in placements)).total_seconds()//60) if placements else None
    person_minutes = sum(int((row.end-row.start).total_seconds()//60)*len(row.cook_ids) for row in placements) if placements else None
    if local_date is not None:
        zone = ZoneInfo(context.household.timezone)
        day_start = datetime.combine(local_date,time.min,zone)
        day_end = datetime.combine(local_date+timedelta(days=1),time.min,zone)
        placements = [row for row in placements if row.start < day_end and day_start < row.end]
        storage_allocations = [row for row in storage_allocations if row.start < day_end and day_start < row.end]
        actual_storage_allocations = [row for row in actual_storage_allocations if row.start < day_end and day_start < row.end]
    result = s.ScheduleView(plan_id=plan.id, plan_revision=plan.revision, timing_revision=configured.revision,
                          input_digest=digest(db, context.household), search_complete=(found.search_complete if found else True) and not any(row.code == 'SEARCH_LIMIT' for row in conflicts),
                          attempts=found.attempts if found else 0,
                          elapsed_minutes=elapsed_minutes, person_minutes=person_minutes, steps=placements, conflicts=conflicts, can_approve=can_approve, storage_allocations=storage_allocations,actual_storage_allocations=actual_storage_allocations,
                          solver_status=solver_status, solver_time_limit_seconds=configured.solver_time_limit_seconds if configured.solver == 'cp_sat' else None,
                          schedule_digest=timeline_digest, release_id=committed.id if committed else None,
                          matches_release=(timeline_digest == schedule_digest_of(committed.schedule_snapshot)) if committed else None)
    return (result, calculated) if with_calculation else result


def storage_view(row):
    return s.StorageView(id=row.id, revision=row.revision, name=row.name,
                         capacity=decimal_string(row.capacity), unit=row.unit, confirmed=row.confirmed,
                         states=row.states,capabilities_confirmed=row.capabilities_confirmed,capabilities_rule_source=row.capabilities_rule_source)


def save_storage(db, household_id, body, now, id=None):
    row = scoped(db, m.KitchenStorage, household_id, id) if id else None
    if row:
        revision(row, body.expected_revision)
    else:
        row = m.KitchenStorage(household_id=household_id, updated_at=now)
        db.add(row)
    row.name, row.unit, row.confirmed = body.name, body.unit, body.confirmed
    row.states, row.capabilities_confirmed, row.capabilities_rule_source = body.states, body.capabilities_confirmed, body.capabilities_rule_source
    row.capacity = Decimal(body.capacity) if body.capacity is not None else None
    if id:
        touch(row, now)
    db.flush()
    return storage_view(row)


def save_allergen(db, household_id, body, now):
    row = m.KitchenAllergen(household_id=household_id, name=body.name, updated_at=now)
    db.add(row)
    db.flush()
    return s.AllergenView(id=row.id, revision=row.revision, name=row.name)


def requirement_view(row):
    return s.RequirementView(expected_revision=row.revision, revision=row.revision, membership_id=row.membership_id,
                             guest_key=row.guest_key, excluded_allergens=row.excluded_allergens, reviewed=row.reviewed)


def requirements(db, household_id):
    return [requirement_view(row) for row in db.scalars(select(m.DinerRequirement).where(m.DinerRequirement.household_id == household_id).order_by(m.DinerRequirement.id))]


def save_requirement(db, household_id, body, now):
    if body.membership_id:
        member = scoped(db, Membership, household_id, body.membership_id)
        if member.left_at:
            fail(422, 'DINER_INACTIVE', 'Choose an active diner.')
    for id in body.excluded_allergens:
        scoped(db, m.KitchenAllergen, household_id, id)
    row = db.scalar(select(m.DinerRequirement).where(m.DinerRequirement.household_id == household_id,
                    m.DinerRequirement.membership_id == body.membership_id if body.membership_id else m.DinerRequirement.guest_key == body.guest_key))
    revision(row, body.expected_revision)
    if row is None:
        row = m.DinerRequirement(household_id=household_id, membership_id=body.membership_id, guest_key=body.guest_key, updated_at=now)
        db.add(row)
    else:
        touch(row, now)
    row.excluded_allergens, row.reviewed = [str(id) for id in body.excluded_allergens], body.reviewed
    db.flush()
    return requirement_view(row)



def workflow_basis(db, household_id, version_id):
    from app.modules.nutrition.models import RecipeIngredient
    from app.modules.inventory.models import RecipeComponent
    parts = [('recipe_version',str(version_id))]
    for model in (RecipeIngredient, RecipeComponent):
        parts.append((model.__tablename__,sorted((str(id),revision) for id,revision in db.execute(
            select(model.id,model.revision).where(model.household_id == household_id,model.recipe_version_id == version_id)))))
    return hashlib.sha256(json.dumps(parts,separators=(',',':')).encode()).hexdigest()



def schedule_digest(rows):
    """Identity of one selected timeline: step, interval and cooks, independent of labels and input digests."""
    values = sorted((row.id, row.start.isoformat(), row.end.isoformat(), sorted(str(id) for id in row.cook_ids)) for row in rows)
    return hashlib.sha256(json.dumps(values, separators=(',', ':')).encode()).hexdigest()


def schedule_digest_of(snapshot):
    return schedule_digest([s.ScheduledStep.model_validate(row) for row in snapshot['steps']])


def current_release(db, household, plan_id, now):
    """The latest approval still valid for these inputs; its timeline is a commitment that the clock cannot move."""
    row = db.scalar(select(m.CookingRelease).where(m.CookingRelease.household_id == household.id,
                    m.CookingRelease.plan_id == plan_id).order_by(m.CookingRelease.sequence.desc()))
    if row is None or not release_current(row, digest(db, household), now):
        return None
    return row


def approve(db, context, plan_id, body, now):
    plan = plans.get_plan(db, context.household.id, plan_id)
    revision(plan, body.expected_revision)
    current_digest = digest(db, context.household)
    existing = db.scalar(select(m.CookingRelease).where(m.CookingRelease.household_id == context.household.id,
                         m.CookingRelease.plan_id == plan_id,m.CookingRelease.input_digest == current_digest,
                         (m.CookingRelease.request_digest == body.input_digest) | (m.CookingRelease.input_digest == body.input_digest)))
    if existing is not None:
        return release_state(existing, current_digest, now)
    if body.input_digest != current_digest:
        fail(409, 'COOKING_INPUT_CHANGED', 'Cooking inputs changed; validate the current schedule again.')
    checked, calculated = calculate(db, context, plan_id, now=now, with_calculation=True)
    if body.schedule_digest is not None and body.schedule_digest != checked.schedule_digest:
        fail(409, 'SCHEDULE_CHANGED', 'The timeline changed since it was reviewed; review the current schedule before approving it.')
    if not checked.can_approve or calculated is None:
        fail(409, 'COOKING_CONFLICT', 'Resolve the current timing, safety and physical-stock conflicts before release.', params={'count':len(checked.conflicts)})
    from app.modules.shopping.service import persist_allocations
    persist_allocations(db, context.household.id, calculated, now)
    from app.modules.inventory.models import Allocation
    own_ids = {meal.production_id for meal in plans.meals_for(db,plan)}
    for allocation in db.scalars(select(Allocation).where(Allocation.household_id == context.household.id,
                                Allocation.production_id.in_(own_ids),Allocation.active.is_(True))):
        if not allocation.manual:
            allocation.manual = True
            touch(allocation,now)
    db.flush()
    # Release is an explicit choice to hold these lots. Fixed reservations enter
    # the digest; keep the original request digest for exact nonduplicating retry.
    current_digest = digest(db,context.household)
    sequence = (db.scalar(select(func.max(m.CookingRelease.sequence)).where(m.CookingRelease.household_id == context.household.id, m.CookingRelease.plan_id == plan_id)) or 0)+1
    row = m.CookingRelease(sequence=sequence, household_id=context.household.id,plan_id=plan_id,actor_membership_id=context.membership.id,
                           input_digest=current_digest,request_digest=body.input_digest,schedule_snapshot=checked.model_dump(mode='json'),updated_at=now)
    db.add(row)
    db.flush()
    return release_state(row, current_digest, now)


def release_view(db, context, plan_id,now):
    plans.get_plan(db, context.household.id, plan_id)
    row = db.scalar(select(m.CookingRelease).where(m.CookingRelease.household_id == context.household.id,
                    m.CookingRelease.plan_id == plan_id).order_by(m.CookingRelease.sequence.desc()))
    return release_state(row, digest(db,context.household), now) if row else None


def release_state(row, input_digest, now):
    return s.ReleaseView(id=row.id, plan_id=row.plan_id, input_digest=row.input_digest, current=release_current(row,input_digest,now),
                         sequence=row.sequence, schedule_digest=schedule_digest_of(row.schedule_snapshot))


def release_current(row,input_digest,now):
    ends = [datetime.fromisoformat(step['end']) for step in row.schedule_snapshot['steps']]
    return row.input_digest == input_digest and bool(ends) and now < max(ends)

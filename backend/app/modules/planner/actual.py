"""Atomic actual inventory mutations; planned dates never execute these writes."""
import hashlib
import json
from datetime import datetime,timedelta
from decimal import Decimal
from sqlalchemy import select, func
from app.core.errors import fail
from app.modules.accounts.models import User
from app.modules.inventory.models import Lot, Allocation, ComponentVersion
from app.modules.inventory.quantities import Quantity, convert, decimal_context
from app.modules.inventory.service import scoped, revision, touch
from app.modules.plans.models import Production, MealEvent, PlannedMeal, Plan
from app.modules.shopping.models import Operation
from app.modules.recipes.nutrition import decimal_string as ds
from . import actual_models as m, actual_schemas as s, safety


def retry(db,context,body,kind,target=''):
    actor = context.membership.user_id
    db.scalar(select(User).where(User.id == actor).with_for_update())
    digest = hashlib.sha256(json.dumps({'kind':kind,'household_id':str(context.household.id),'target':str(target),
        **body.model_dump(mode='json')},sort_keys=True,separators=(',',':')).encode()).hexdigest()
    row = db.scalar(select(Operation).where(Operation.actor_id == actor,Operation.client_operation_id == body.client_operation_id))
    if row and (row.kind != kind or row.request_digest != digest):
        fail(409,'OPERATION_ID_REUSED','Use a new operation ID for different request content.')
    return row.result if row else None, digest


def remember(db,context,body,kind,digest,result,now):
    db.add(Operation(actor_id=context.membership.user_id,household_id=context.household.id,
        client_operation_id=body.client_operation_id,kind=kind,item_id=None,request_digest=digest,
        result=result.model_dump(mode='json'),updated_at=now))
    db.flush()
    return result


def lot_history(row):
    provenance = row.provenance or {}
    return safety.History(str(row.id),row.available_at,row.deadline_policy,row.use_by,row.rule_source,row.storage_confirmed,
        row.prepared_at,row.opened_at,row.cooled_at,row.frozen_at,row.thawed_at,
        **provenance_flags(provenance))


def finished_view(row):
    return s.FinishedView(id=row.id,revision=row.revision,production_id=row.production_id,batch_id=row.batch_id,
        quantity=ds(row.quantity),status=row.status,history=row.history)


def finished(db,household_id):
    return [finished_view(row) for row in db.scalars(select(m.FinishedFood).where(m.FinishedFood.household_id == household_id).order_by(m.FinishedFood.updated_at.desc(),m.FinishedFood.id))]


def no_future(at,now):
    if at > now:
        fail(422,'ACTUAL_TIME_IN_FUTURE','Record completed physical actions using actual past or current instants.')


def input_problems(histories,id,at):
    # A batch recorded without stock has no input history to check; its output
    # still needs its own explicit storage and deadline review.
    return safety.validate(histories,(safety.Consumption(id,at,tuple(row.id for row in histories)),)) if histories else ()


@decimal_context
def complete(db,context,body,now):
    previous,digest = retry(db,context,body,'cooking_batch')
    if previous:
        return s.BatchView.model_validate(previous)
    household_id = context.household.id
    identity = scoped(db,Production if body.production_id else ComponentVersion,household_id,body.production_id or body.component_version_id)
    revision(identity,body.expected_revision)
    no_future(body.completed_at,now)
    for key in ('available_at','prepared_at','opened_at','cooled_at','frozen_at','thawed_at'):
        at = getattr(body.output,key)
        if at is not None:
            no_future(at,now)
    if body.production_id and body.unit != 'count':
        fail(422,'ACTUAL_OUTPUT_UNIT','Recipe output is recorded in actual serving units (count).')
    if body.component_version_id and convert(Quantity(Decimal(body.actual_quantity),body.unit),identity.unit) is None:
        fail(422,'COMPONENT_UNIT_CONFLICT','Use units compatible with the component output.')
    if body.production_id and (identity.actual_portions or Decimal(0))+Decimal(body.actual_quantity) >= Decimal('10000000000'):
        fail(422,'PRODUCTION_QUANTITY_LIMIT','Actual production exceeds the supported quantity.')
    lots = [(scoped(db,Lot,household_id,item.lot_id),item) for item in body.inputs]
    allocations = db.scalars(select(Allocation).where(Allocation.household_id == household_id,Allocation.active.is_(True))).all()
    def own(row):
        return row.production_id == body.production_id if body.production_id else row.need_key.startswith(f'component:{body.component_version_id}:')
    histories = []
    for lot,item in lots:
        revision(lot,item.expected_revision)
        if lot.status != 'available':
            fail(409,'ACTUAL_INPUT_UNAVAILABLE','Review the physical input lot status.')
        held = sum((row.quantity for row in allocations if row.lot_id == lot.id and row.manual and not own(row)),Decimal(0))
        if Decimal(item.quantity) > lot.quantity-held:
            fail(409,'STOCK_OVERALLOCATED','The actual input exceeds unreserved physical stock.')
        histories.append(lot_history(lot))
    problems = input_problems(tuple(histories),'actual-input',body.prepared_at)
    output = body.output.as_history('output')
    problems += safety.validate((output,),())
    deadlines = [row.use_by for row in histories if row.use_by is not None]
    extension = deadlines and (output.use_by is None or output.use_by > min(deadlines))
    if body.status == 'available' and Decimal(body.actual_quantity) > 0 and (problems or extension):
        fail(409,'ACTUAL_SAFETY_CONFLICT','Review the original input/output history or record the output in quarantine.',
             params={'reasons':sorted({row.reason for row in problems}|({'INPUT_DEADLINE_EXTENSION'} if extension else set()))})
    snapshots = [{**safety_snapshot(lot), 'quantity_used':item.quantity,'unit':lot.unit,'lot_revision':lot.revision} for lot,item in lots]
    batch = m.CookingBatch(household_id=household_id,actor_membership_id=context.membership.id,
        production_id=body.production_id,component_version_id=body.component_version_id,
        actual_quantity=Decimal(body.actual_quantity),unit=body.unit,prepared_at=body.prepared_at,completed_at=body.completed_at,
        input_snapshot=snapshots,updated_at=now)
    db.add(batch)
    db.flush()
    # Explicit completion retires the affected production/component holds. Other
    # fixed production holds remain protected; generated assignments are derived.
    for row in allocations:
        if not row.manual or own(row):
            row.active = False
            touch(row,now)
    db.flush()  # Capacity triggers must observe released holds before stock shrinks.
    for lot,item in lots:
        lot.quantity -= Decimal(item.quantity)
        if lot.quantity == 0:
            lot.status = 'consumed'
        touch(lot,now)
        db.add(m.CookingInput(household_id=household_id,batch_id=batch.id,lot_id=lot.id,quantity=Decimal(item.quantity),updated_at=now))
    food_id = lot_id = None
    if Decimal(body.actual_quantity) > 0:
        if body.production_id:
            food = m.FinishedFood(household_id=household_id,batch_id=batch.id,production_id=body.production_id,
                quantity=Decimal(body.actual_quantity),status=body.status,history=body.output.model_dump(mode='json'),updated_at=now)
            db.add(food)
            db.flush()
            food_id = food.id
        else:
            fields = body.output.model_dump(exclude={'freezing_suitable','thawing_confirmed'})
            food = Lot(household_id=household_id,component_version_id=body.component_version_id,ingredient_id=None,
                quantity=Decimal(body.actual_quantity),unit=body.unit,status=body.status,
                provenance={'cooking_batch_id':str(batch.id),'freezing_suitable':'confirmed' if body.output.freezing_suitable is True else 'unconfirmed',
                    'thawing':'confirmed' if body.output.thawing_confirmed else 'unconfirmed'},updated_at=now,**fields)
            db.add(food)
            db.flush()
            lot_id = food.id
    batch.output_food_id,batch.output_lot_id = food_id,lot_id
    db.flush()
    if body.storage is not None and (food_id or lot_id):
        from .placements import save_fact
        save_fact(db,context.household.id,batch,body.storage,0,now,context.membership.id)
    if body.production_id:
        identity.actual_portions = (identity.actual_portions or Decimal(0))+Decimal(body.actual_quantity)
        touch(identity,now)
    result = s.BatchView(id=batch.id,production_id=body.production_id,component_version_id=body.component_version_id,
        actual_quantity=body.actual_quantity,unit=body.unit,food_id=food_id,lot_id=lot_id)
    return remember(db,context,body,'cooking_batch',digest,result,now)


def safety_snapshot(lot):
    return {'lot_id':str(lot.id),'ingredient_id':str(lot.ingredient_id) if lot.ingredient_id else None,
        'component_version_id':str(lot.component_version_id) if lot.component_version_id else None,
        'history':{key:getattr(lot,key).isoformat() if getattr(lot,key) is not None else None
            for key in ('available_at','prepared_at','opened_at','cooled_at','frozen_at','thawed_at','use_by','best_before')},
        'deadline_policy':lot.deadline_policy,'rule_source':lot.rule_source,'storage_confirmed':lot.storage_confirmed,
        'provenance':lot.provenance}


def outcome_row(db,household_id,event_id):
    scoped(db,MealEvent,household_id,event_id)
    return db.scalar(select(m.MealOutcome).where(m.MealOutcome.household_id == household_id,m.MealOutcome.event_id == event_id))


def outcome_view(db,household_id,event_id,row=None):
    row = row or outcome_row(db,household_id,event_id)
    quantity = db.scalar(select(func.sum(m.MealConsumption.quantity)).where(m.MealConsumption.household_id == household_id,m.MealConsumption.event_id == event_id)) or Decimal(0)
    return s.OutcomeView(event_id=event_id,revision=row.revision if row else 0,closed=row.closed if row else False,consumed_quantity=ds(quantity))


def set_outcome(db,household_id,event_id,expected,closed,now):
    row = outcome_row(db,household_id,event_id)
    if (row.revision if row else 0) != expected:
        fail(409,'REVISION_CONFLICT','Review the current meal outcome before recording another action.')
    if row:
        row.closed = closed
        touch(row,now)
    else:
        row = m.MealOutcome(household_id=household_id,event_id=event_id,closed=closed,updated_at=now)
        db.add(row)
    db.flush()
    return row


@decimal_context
def consume(db,context,event_id,body,now):
    previous,digest = retry(db,context,body,'meal_consumption',event_id)
    if previous:
        return s.OutcomeView.model_validate(previous)
    food = scoped(db,m.FinishedFood,context.household.id,body.food_id)
    revision(food,body.expected_revision)
    no_future(body.at,now)
    # Only the current confirmed event can debit its own production's food.
    meal = db.scalar(select(PlannedMeal).join(Plan,Plan.id == PlannedMeal.plan_id).where(
        PlannedMeal.household_id == context.household.id,PlannedMeal.event_id == event_id,Plan.state == 'confirmed'))
    if meal is None:
        fail(409,'ACTUAL_MEAL_NOT_CURRENT','Confirm the current meal plan before recording consumption.')
    if food.production_id != meal.production_id:
        fail(409,'ACTUAL_PRODUCTION_CONFLICT','The food belongs to a different production.')
    current = outcome_row(db,context.household.id,event_id)
    if current and current.closed:
        fail(409,'MEAL_ALREADY_CLOSED','Explicitly reopen the meal before adding consumption.')
    if food.status != 'available' or Decimal(body.quantity) > food.quantity:
        fail(409,'ACTUAL_FOOD_UNAVAILABLE','The recorded quantity exceeds available finished food.')
    effective_history = food_history_at(db,food,body.at)
    history = effective_history.as_history(str(food.id))
    problems = safety.validate((history,),(safety.Consumption(str(event_id),body.at,(history.id,)),))
    if problems:
        fail(409,'ACTUAL_SAFETY_CONFLICT','Review the original food history before recording consumption.',params={'reasons':sorted({row.reason for row in problems})})
    row = set_outcome(db,context.household.id,event_id,body.expected_outcome_revision,body.close_meal,now)
    food.quantity -= Decimal(body.quantity)
    if food.quantity == 0:
        food.status = 'consumed'
    touch(food,now)
    db.add(m.MealConsumption(household_id=context.household.id,event_id=event_id,food_id=food.id,
        actor_membership_id=context.membership.id,quantity=Decimal(body.quantity),at=body.at,
        snapshot={'history':effective_history.model_dump(mode='json'),'recorded_history':food.history,
                  'batch_id':str(food.batch_id),'production_id':str(food.production_id)},updated_at=now))
    db.flush()
    result = outcome_view(db,context.household.id,event_id,row)
    return remember(db,context,body,'meal_consumption',digest,result,now)


def save_outcome(db,context,event_id,body,now):
    previous,digest = retry(db,context,body,'meal_outcome',event_id)
    if previous:
        return s.OutcomeView.model_validate(previous)
    row = set_outcome(db,context.household.id,event_id,body.expected_revision,body.closed,now)
    return remember(db,context,body,'meal_outcome',digest,outcome_view(db,context.household.id,event_id,row),now)


def plan_outcomes(db,household_id,plan_id):
    scoped(db,Plan,household_id,plan_id)
    events = db.scalars(select(PlannedMeal.event_id).where(PlannedMeal.household_id == household_id,PlannedMeal.plan_id == plan_id).order_by(PlannedMeal.event_id)).all()
    rows = {row.event_id:row for row in db.scalars(select(m.MealOutcome).where(m.MealOutcome.household_id == household_id,m.MealOutcome.event_id.in_(events)))}
    eaten = dict(db.execute(select(m.MealConsumption.event_id,func.sum(m.MealConsumption.quantity)).where(m.MealConsumption.household_id == household_id,
        m.MealConsumption.event_id.in_(events)).group_by(m.MealConsumption.event_id)).all())
    return [s.OutcomeView(event_id=event,revision=rows[event].revision if event in rows else 0,closed=rows[event].closed if event in rows else False,
        consumed_quantity=ds(eaten.get(event,Decimal(0)))) for event in events]


@decimal_context
def cooking_inputs(db,household_id,production_id,now):
    """Suggest currently usable stock for the production's reviewed recipe lines.

    The person cooking confirms or replaces every quantity. Unmapped lines and
    shortages are listed, never estimated; nothing is reserved or spent here.
    """
    from decimal import ROUND_DOWN
    from app.modules.inventory import allocation as stock
    from app.modules.inventory.models import RecipeComponent
    from app.modules.nutrition.models import Ingredient, RecipeIngredient
    from app.modules.plans.service import effective_base
    from app.modules.recipes.models import RecipeVersion
    from app.modules.shopping import engine
    production = scoped(db,Production,household_id,production_id)
    rest = production.yield_portions-(production.actual_portions or Decimal(0))
    servings = rest if rest > 0 else production.yield_portions
    if not production.recipe_version_id:
        return s.CookingInputsView(production_id=production.id,servings=ds(servings),inputs=[],missing=[])
    base = effective_base(db,db.get(RecipeVersion,production.recipe_version_id))
    references = {row.source_line_id:row for row in db.scalars(select(RecipeComponent).where(
        RecipeComponent.household_id == household_id,RecipeComponent.recipe_version_id == production.recipe_version_id))}
    needs,lines,missing = [],{},[]
    for line in db.scalars(select(RecipeIngredient).where(RecipeIngredient.household_id == household_id,
            RecipeIngredient.recipe_version_id == production.recipe_version_id).order_by(RecipeIngredient.position)):
        ref = references.get(line.id)
        ingredient = db.get(Ingredient,line.ingredient_id) if line.ingredient_id else None
        if ref:
            definition = db.get(ComponentVersion,ref.component_version_id)
            valid,amount,unit = ref.confirmed,ref.output_quantity,ref.unit
            key = stock.StockKey('component',str(definition.id),definition.preparation_variant)
        else:
            valid = line.purchase_confirmed and ingredient is not None and ingredient.state != 'unknown' and line.purchase_qty is not None and bool(line.purchase_unit)
            amount,unit = line.purchase_qty,line.purchase_unit
            key = stock.StockKey('ingredient',str(ingredient.id),ingredient.state) if valid else None
        if not valid or not base:
            missing.append(s.MissingInput(source_id=line.id,raw_line=line.raw_line,code='UNRESOLVED',quantity=None,unit=None,lot_conflicts=[]))
        elif amount > 0:
            lines[str(line.id)] = line
            needs.append(stock.Need(str(line.id),str(production.id),key,Quantity(amount*servings/base,unit),now,now+timedelta(microseconds=1)))
    # Stock another production holds manually stays protected, as in complete().
    held = [stock.Reservation(str(row.lot_id),row.need_key,row.quantity) for row in db.scalars(select(Allocation).where(
        Allocation.household_id == household_id,Allocation.active.is_(True),Allocation.manual.is_(True),Allocation.production_id != production.id))]
    lots = engine.lots_for(db,household_id)
    known = {lot.id for lot in lots}
    result = stock.allocate(needs,lots,[row for row in held if row.lot_id in known],conversions=engine.conversions_for(db,household_id))
    used = {}
    for row in result.allocations:
        total,unit = used.get(row.lot_id,(Decimal(0),row.lot_quantity.unit))
        used[row.lot_id] = total+row.lot_quantity.value,unit
    step = Decimal('0.0001')
    for need in needs:
        left = result.remaining[need.id].value.quantize(step)
        if left > 0:
            line = lines[need.id]
            missing.append(s.MissingInput(source_id=line.id,raw_line=line.raw_line,code='NOT_IN_STOCK',quantity=ds(left),unit=need.quantity.unit,
                lot_conflicts=sorted({code for _,code in result.rejected[need.id]})))
    inputs = [(lot,value.quantize(step,rounding=ROUND_DOWN),unit) for lot,(value,unit) in sorted(used.items())]
    return s.CookingInputsView(production_id=production.id,servings=ds(servings),
        inputs=[s.PlannedInput(lot_id=lot,quantity=ds(value),unit=unit) for lot,value,unit in inputs if value > 0],missing=missing)


def remaining_meals(db,household,meals,quantities):
    """Deduct explicit meal outcomes, then safe remaining finished servings.

    Without reviewed meal instants, food made or thawed during the meal's local
    day counts, and its deadline must still cover that entire day. Frozen food
    counts as planned: it is not bought or cooked again, its paused deadline does
    not run, and only a recorded thaw makes it edible.
    """
    from datetime import time
    from zoneinfo import ZoneInfo
    from app.modules.plans.models import PlanTiming
    from app.modules.inventory import allocation as stock
    from app.modules.inventory.fulfillment import MealRequirement, calculate
    if not meals:
        return calculate((),())
    event_ids = {meal.event_id for meal in meals}
    plan_ids = {meal.plan_id for meal in meals}
    production_ids = {meal.production_id for meal in meals}
    zone = ZoneInfo(household.timezone)
    times = {}
    meal_events = dict(db.execute(select(PlannedMeal.id,PlannedMeal.event_id).where(PlannedMeal.household_id == household.id,PlannedMeal.plan_id.in_(plan_ids))).all())
    for row in db.scalars(select(PlanTiming).join(Plan,Plan.id == PlanTiming.plan_id).where(
            PlanTiming.household_id == household.id,PlanTiming.plan_id.in_(plan_ids),
            PlanTiming.plan_revision == Plan.revision,Plan.state != 'superseded')):
        for entry in row.settings['meals']:
            from uuid import UUID
            event = meal_events.get(UUID(entry['meal_id']))
            if event:
                times[event] = datetime.fromisoformat(entry['at'])
    consumed = dict(db.execute(select(m.MealConsumption.event_id,func.sum(m.MealConsumption.quantity)).where(
        m.MealConsumption.household_id == household.id,m.MealConsumption.event_id.in_(event_ids)).group_by(m.MealConsumption.event_id)).all())
    closed = set(db.scalars(select(m.MealOutcome.event_id).where(m.MealOutcome.household_id == household.id,m.MealOutcome.event_id.in_(event_ids),m.MealOutcome.closed.is_(True))))
    requirements = []
    for meal in meals:
        last = datetime.combine(meal.local_date+timedelta(days=1),time.min,zone)
        at = times.get(meal.event_id,last-timedelta(microseconds=1))
        requirements.append(MealRequirement(str(meal.event_id),str(meal.production_id),str(meal.recipe_version_id) if meal.recipe_version_id else None,
            quantities[meal.id],consumed.get(meal.event_id,Decimal(0)),meal.event_id in closed,at,
            at+timedelta(microseconds=1)))
    lots = []
    for row in db.scalars(select(m.FinishedFood).where(m.FinishedFood.household_id == household.id,m.FinishedFood.production_id.in_(production_ids))):
        history = s.FoodHistory.model_validate(row.history).as_history(str(row.id))
        production = db.get(Production,row.production_id)
        frozen = is_frozen(history)
        problems = safety.validate((history,),() if frozen else (safety.Consumption('ready',history.available_at,(history.id,)),))
        from . import placements
        batch = db.get(m.CookingBatch,row.batch_id)
        placement = placements.row_for(db,household.id,batch.id)
        storage_problem = placements.review_problem(db,batch,row,placement)
        if frozen and storage_problem == 'FREEZER_SPACE_UNCONFIRMED':
            storage_problem = None  # It already lies in a freezer; only scheduling budgets that space.
        ready = max(history.available_at,placement.since) if placement else history.available_at
        lots.append(stock.Lot(str(row.id),stock.StockKey('recipe',str(row.production_id),str(production.recipe_version_id) if production.recipe_version_id else 'manual'),
            Quantity(row.quantity,'count'),ready,None if frozen else history.use_by,
            'not_required' if frozen and history.deadline_policy == 'exclusive' else history.deadline_policy,
            history.storage_confirmed and storage_problem is None,row.status if not problems else 'quarantined'))
    return calculate(tuple(requirements),tuple(lots))


def batch_nutrition_view(db,row):
    from app.modules.nutrition.actual import batch_nutrition
    from app.modules.nutrition.calculations import METRICS
    from app.modules.nutrition.schemas import ActualBatchNutritionView,MetricCoverage
    computed = batch_nutrition(db,row)
    result = computed['result']
    known = [metric for metric in METRICS if result.totals[metric] is not None]
    return ActualBatchNutritionView(source_version=computed['fingerprint'],
        status='complete' if len(known) == len(METRICS) else 'partial' if known else 'unknown',
        output_quantity=ds(row.actual_quantity),unit=row.unit,
        per_batch={metric:ds(result.totals[metric]) for metric in METRICS},per_unit={metric:ds(result.per_unit[metric]) for metric in METRICS},
        known_per_batch={metric:ds(result.known_totals[metric]) for metric in METRICS},
        coverage={metric:MetricCoverage(known_inputs=value.known_inputs,total_inputs=value.total_inputs,known_edible_g=ds(value.known_edible_g),
            total_edible_g=ds(value.total_edible_g),complete=value.complete) for metric,value in result.coverage.items()},
        retention_reviewed=dict(result.retention_reviewed),unrecorded_inputs=list(result.unrecorded),unplanned_inputs=list(result.unplanned))


@decimal_context
def consumption_nutrition(db,household_id,event_id):
    """Sum recorded servings times each batch's recorded per-serving nutrition.

    Consumption is recorded per shared meal, not per person, so no diner split is invented.
    """
    import hashlib,json
    from app.modules.nutrition.actual import batch_nutrition
    from app.modules.nutrition.calculations import METRICS
    from app.modules.nutrition.schemas import ActualConsumptionNutritionView,ConsumptionCoverage,ConsumptionEntryView
    scoped(db,MealEvent,household_id,event_id)
    rows = db.scalars(select(m.MealConsumption).where(m.MealConsumption.household_id == household_id,
        m.MealConsumption.event_id == event_id).order_by(m.MealConsumption.at,m.MealConsumption.id)).all()
    cache,entries,prints = {},[],[]
    totals = {metric:Decimal(0) for metric in METRICS}
    known_totals = {metric:Decimal(0) for metric in METRICS}
    counts = {metric:0 for metric in METRICS}
    for row in rows:
        food = db.get(m.FinishedFood,row.food_id)
        if food.batch_id not in cache:
            cache[food.batch_id] = batch_nutrition(db,db.get(m.CookingBatch,food.batch_id))
        computed = cache[food.batch_id]
        prints.append((str(row.id),computed['fingerprint']))
        entries.append(s_entry(row,food))
        per_unit = computed['result'].per_unit
        for metric in METRICS:
            if per_unit[metric] is None:
                totals[metric] = None
                continue
            counts[metric] += 1
            known_totals[metric] += row.quantity*per_unit[metric]
            if totals[metric] is not None:
                totals[metric] += row.quantity*per_unit[metric]
    quantity = sum((row.quantity for row in rows),Decimal(0))
    shown = {metric:totals[metric] if rows else None for metric in METRICS}
    known = [metric for metric in METRICS if shown[metric] is not None]
    status = 'none' if not rows else 'complete' if len(known) == len(METRICS) else 'partial' if known else 'unknown'
    return ActualConsumptionNutritionView(event_id=event_id,status=status,consumed_quantity=ds(quantity),
        source_version=hashlib.sha256(json.dumps(prints).encode()).hexdigest(),
        totals={metric:ds(shown[metric]) for metric in METRICS},known_totals={metric:ds(known_totals[metric]) for metric in METRICS},
        coverage={metric:ConsumptionCoverage(known_consumptions=counts[metric],total_consumptions=len(rows),
            complete=bool(rows) and counts[metric] == len(rows)) for metric in METRICS},entries=entries)


def s_entry(row,food):
    from app.modules.nutrition.schemas import ConsumptionEntryView
    return ConsumptionEntryView(consumption_id=row.id,batch_id=food.batch_id,food_id=food.id,quantity=ds(row.quantity),at=row.at)


def batches(db,household_id):
    return [s.BatchRecordView(id=row.id,production_id=row.production_id,component_version_id=row.component_version_id,
        actual_quantity=ds(row.actual_quantity),unit=row.unit,prepared_at=row.prepared_at,completed_at=row.completed_at,
        output_food_id=row.output_food_id,output_lot_id=row.output_lot_id,
        input_snapshot=row.input_snapshot,nutrition=batch_nutrition_view(db,row)) for row in db.scalars(select(m.CookingBatch).where(
            m.CookingBatch.household_id == household_id).order_by(m.CookingBatch.completed_at.desc(),m.CookingBatch.id))]


def snapshot_history(snapshot):
    fields = {key:datetime.fromisoformat(value) if value else None for key,value in snapshot['history'].items()
              if key != 'best_before'}
    provenance = snapshot['provenance']
    return safety.History(snapshot['lot_id'],deadline_policy=snapshot['deadline_policy'],
        rule_source=snapshot['rule_source'],storage_confirmed=snapshot['storage_confirmed'],
        **provenance_flags(provenance),**fields)


def is_frozen(history):
    return history.frozen_at is not None and history.thawed_at is None


def freezer_pause(history):
    if history.frozen_at is None or history.thawed_at is None:
        return timedelta(0)
    return max(timedelta(0),history.thawed_at-history.frozen_at)


def update_food(db,context,food_id,body,now):
    previous,digest = retry(db,context,body,'food_update',food_id)
    if previous:
        return s.FinishedView.model_validate(previous)
    food = scoped(db,m.FinishedFood,context.household.id,food_id)
    revision(food,body.expected_revision)
    if food.status in ('discarded','consumed'):
        fail(409,'ACTUAL_FOOD_TERMINAL','Consumed or discarded food cannot be physically restored.')
    before = finished_view(food)
    history = body.history or s.FoodHistory.model_validate(food.history)
    original = s.FoodHistory.model_validate(food.history)
    if history.prepared_at != original.prepared_at or history.available_at < original.available_at:
        fail(409,'LOT_PROVENANCE_IMMUTABLE','Retain the original preparation and availability history.')
    for key in ('opened_at','cooled_at','frozen_at','thawed_at'):
        at = getattr(original,key)
        if at is not None and getattr(history,key) != at:
            fail(409,'LOT_PROVENANCE_IMMUTABLE','Retain original recorded lifecycle transitions.')
    # Freezing pauses a deadline: once thawed, at most the time that was left when
    # the food was frozen runs on. Nothing else ever moves a deadline later.
    thawing = freezer_pause(history) if original.thawed_at is None else timedelta(0)
    if original.use_by is not None and (history.use_by is None or history.use_by > original.use_by+thawing):
        fail(409,'ACTUAL_SAFETY_CONFLICT','The original food deadline cannot be extended.',params={'reasons':['DEADLINE_EXTENSION']})
    for key in ('available_at','prepared_at','opened_at','cooled_at','frozen_at','thawed_at'):
        at = getattr(history,key)
        if at is not None:
            no_future(at,now)
    status = {'storage':food.status,'quarantine':'quarantined','release':'available','discard':food.status}[body.action]
    if body.action != 'discard' and status == 'available':
        batch = scoped(db,m.CookingBatch,context.household.id,food.batch_id)
        parents = tuple(snapshot_history(row) for row in batch.input_snapshot)
        problems = input_problems(parents,'original-inputs',batch.prepared_at)
        problems += safety.validate((history.as_history(str(food.id)),),())
        deadlines = [row.use_by for row in parents if row.use_by is not None]
        extension = deadlines and (history.use_by is None or history.use_by > min(deadlines)+freezer_pause(history))
        if problems or extension:
            fail(409,'ACTUAL_SAFETY_CONFLICT','Review the original input/output history before making this food available.',
                 params={'reasons':sorted({row.reason for row in problems}|({'INPUT_DEADLINE_EXTENSION'} if extension else set()))})
    food.history = history.model_dump(mode='json')
    food.status = status
    if body.action == 'discard':
        quantity = Decimal(body.quantity) if body.quantity is not None else food.quantity
        if quantity > food.quantity:
            fail(409,'ACTUAL_FOOD_UNAVAILABLE','Disposal exceeds the remaining physical food.')
        food.quantity -= quantity
        if food.quantity == 0:
            food.status = 'discarded'
    touch(food,now)
    db.flush()
    after = finished_view(food)
    db.add(m.FoodChange(household_id=context.household.id,food_id=food.id,actor_membership_id=context.membership.id,
        food_revision=food.revision,action=body.action,reason=body.reason.strip(),before_snapshot=before.model_dump(mode='json'),after_snapshot=after.model_dump(mode='json'),updated_at=now))
    return remember(db,context,body,'food_update',digest,after,now)


def food_history(db,household_id,food_id):
    scoped(db,m.FinishedFood,household_id,food_id)
    return [s.FoodChangeView(id=row.id,food_id=row.food_id,at=row.updated_at,action=row.action,reason=row.reason,
        before=row.before_snapshot,after=row.after_snapshot) for row in db.scalars(select(m.FoodChange).where(
            m.FoodChange.household_id == household_id,m.FoodChange.food_id == food_id).order_by(m.FoodChange.food_revision))]


def food_history_at(db,food,at):
    """Use recorded original readiness and only transitions completed by at.

    This permits a late entry for fresh food eaten before later freezing. The
    current immutable audit still retains every transition and original deadline.
    No earlier availability is invented for an initially thawed-only record.
    """
    current = s.FoodHistory.model_validate(food.history)
    changes = db.scalars(select(m.FoodChange).where(m.FoodChange.household_id == food.household_id,
        m.FoodChange.food_id == food.id).order_by(m.FoodChange.food_revision)).all()
    original = s.FoodHistory.model_validate(changes[0].before_snapshot['history']) if changes else current
    values = current.model_dump()
    if current.thawed_at is not None and current.thawed_at > at:
        # The deadline that resumed at a later thaw did not apply yet.
        thaw = next((row for row in changes if row.before_snapshot['history']['thawed_at'] is None and row.after_snapshot['history']['thawed_at'] is not None),None)
        if thaw:
            before = s.FoodHistory.model_validate(thaw.before_snapshot['history'])
            values['use_by'],values['deadline_policy'] = before.use_by,before.deadline_policy
    for key in ('opened_at','cooled_at','frozen_at','thawed_at'):
        value = values[key]
        if value is not None and value > at:
            values[key] = None
    values['available_at'] = max(value for value in (original.available_at,values['cooled_at'],values['thawed_at']) if value is not None)
    return s.FoodHistory.model_validate(values)


def provenance_flags(provenance):
    # Accept both the established stock UI spelling and the first actual-ledger
    # earlier spelling, without treating any other truthy string as review.
    return {'freezing_suitable':provenance.get('freezing_suitable') in ('confirmed','true'),
        'thawing_confirmed':provenance.get('thawing') == 'confirmed' or provenance.get('thawing_confirmed') == 'true'}

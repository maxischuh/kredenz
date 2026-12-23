"""Transactional weekly plans with independent consumption and production identities."""
from decimal import Decimal
from uuid import UUID
from sqlalchemy import select
from app.core.errors import fail
from app.modules.accounts.models import Membership
from app.modules.recipes.models import RecipeVersion, RecipeOverride
from app.modules.recipes.nutrition import decimal_string
from app.modules.rounds.models import Round, RoundRecipe
from app.modules.rounds import service as rounds
from app.modules.rounds.matching import evaluate
from app.modules.plans import demand
from app.modules.plans.models import Plan, PlannedMeal, MealDiner, Production, MealEvent
from app.modules.plans.schemas import DinerInput, DinerView, MealInput, MealView, PlanConflict, PlanView, ProductionView


def get_plan(db,household_id,plan_id):
    plan=db.scalar(select(Plan).where(Plan.household_id==household_id,Plan.id==plan_id))
    if plan is None:
        fail(404,'NOT_FOUND','The plan was not found.')
    return plan


def meals_for(db,plan):
    return db.scalars(select(PlannedMeal).where(PlannedMeal.household_id==plan.household_id,PlannedMeal.plan_id==plan.id).order_by(PlannedMeal.local_date,PlannedMeal.slot,PlannedMeal.id)).all()


def diners_for(db,meal):
    return db.scalars(select(MealDiner).where(MealDiner.household_id==meal.household_id,MealDiner.meal_id==meal.id).order_by(MealDiner.id)).all()


def effective_base(db,version,serving_overrides=None):
    override=serving_overrides.get(version.recipe_id) if serving_overrides is not None else db.scalar(select(RecipeOverride).where(RecipeOverride.household_id==version.household_id,RecipeOverride.recipe_id==version.recipe_id,RecipeOverride.field=='servings'))
    return (None if override.needs_review else Decimal(override.value_json)) if override else version.servings


def as_demand(db,meal):
    return demand.Meal(meal.local_date,meal.slot,str(meal.production_id),str(meal.recipe_version_id) if meal.recipe_version_id else 'manual:'+str(meal.production_id),
        tuple(demand.Diner(str(diner.membership_id) if diner.membership_id else None,diner.guest_key,diner.portions) for diner in diners_for(db,meal)))


def active_confirmed_meals(db,household_id):
    return db.scalars(select(PlannedMeal).join(Plan,(Plan.household_id==PlannedMeal.household_id)&(Plan.id==PlannedMeal.plan_id)).where(PlannedMeal.household_id==household_id,Plan.state=='confirmed')).all()


def calculate(db,plan):
    own=meals_for(db,plan)
    confirmed=active_confirmed_meals(db,plan.household_id)
    # This candidate replaces its week, while keeping production shared with other weeks.
    external=[meal for meal in confirmed if get_plan(db,plan.household_id,meal.plan_id).week_start!=plan.week_start]
    proposed=[*external,*own]
    baseline={item.production_key:item.servings for item in demand.production_demand([as_demand(db,meal) for meal in confirmed],{})}
    target_ids={meal.production_id for meal in own}
    if plan.based_on_plan_id:
        target_ids.update(meal.production_id for meal in meals_for(db,get_plan(db,plan.household_id,plan.based_on_plan_id)))
    bases={}
    for meal in proposed:
        if meal.recipe_version_id:
            version=db.get(RecipeVersion,meal.recipe_version_id)
            bases[str(version.id)]=effective_base(db,version)
    grouping={item.production_key:item for item in demand.production_demand([as_demand(db,meal) for meal in proposed],bases)}
    round_record=db.get(Round,plan.round_id) if plan.round_id else None
    table=rounds.table(db,round_record) if round_record else None
    eligible=table.voters if table else set()
    round_complete=table.progress().complete if table else False
    round_recipes={entry.version_id:entry.recipe_id for entry in db.scalars(select(RoundRecipe).where(RoundRecipe.household_id==plan.household_id,RoundRecipe.round_id==plan.round_id))} if round_record else {}
    conflicts=[];productions=[];delta={}
    for production_id in sorted(target_ids):
        production=db.get(Production,production_id)
        item=grouping.get(str(production_id))
        amount=item.servings if item else Decimal(0)
        previous=baseline.get(str(production_id),Decimal(0))
        delta[str(production_id)]=decimal_string(amount-previous)
        if amount>=Decimal('10000000000'):
            conflicts.append(PlanConflict(code='PRODUCTION_QUANTITY_LIMIT',production_id=production_id))
        voting_diners=set()
        for meal in proposed:
            if meal.production_id==production_id:
                voting_diners.update(diner.membership_id for diner in diners_for(db,meal) if diner.membership_id in eligible)
        status='manual'
        if round_record and item and production.recipe_version_id:
            recipe_id=round_recipes.get(production.recipe_version_id)
            choices=table.votes.get(recipe_id,{})
            if recipe_id is None or (round_complete and evaluate(eligible,choices).status=='pending'):
                # Nobody had to vote on this dish, so adding it by hand is a choice, not a contradiction.
                conflicts.append(PlanConflict(code='RECIPE_OUTSIDE_ROUND',production_id=production_id,severity='warning'))
            elif not round_complete and evaluate(eligible,choices).status!='matched':
                status='pending'
                conflicts.append(PlanConflict(code='ROUND_INCOMPLETE',production_id=production_id))
            else:
                result=evaluate(voting_diners,choices)
                status=result.status
                if status in ('rejected','review','pending'):
                    conflicts.append(PlanConflict(code='MEAL_VOTE_CONFLICT',production_id=production_id,params={'status':status}))
        base=bases.get(str(production.recipe_version_id)) if production.recipe_version_id else None
        if item and production.recipe_version_id and base is None:
            conflicts.append(PlanConflict(code='UNKNOWN_SERVINGS',production_id=production_id))
        if item and production.manual_title:
            conflicts.append(PlanConflict(code='MANUAL_MEAL',production_id=production_id,severity='warning'))
        if production.actual_portions is not None and amount>production.actual_portions:
            conflicts.append(PlanConflict(code='INSUFFICIENT_PRODUCTION',production_id=production_id,params={'available':decimal_string(production.actual_portions),'required':decimal_string(amount)}))
        productions.append(ProductionView(production_id=production_id,recipe_version_id=production.recipe_version_id,manual_title=production.manual_title,
            servings=decimal_string(amount),base_servings=decimal_string(base),scale_factor=decimal_string(item.scale_factor) if item else '0',
            voter_ids=sorted(voting_diners),match_status=status,existing_servings=decimal_string(previous),demand_delta=delta[str(production_id)]))
    for meal in own:
        for diner in diners_for(db,meal):
            if diner.membership_id and db.get(Membership,diner.membership_id).left_at is not None:
                conflicts.append(PlanConflict(code='DINER_INACTIVE',production_id=meal.production_id))
    return productions,conflicts,delta


def view(db,plan,operation_delta=None):
    meals=[]
    for meal in meals_for(db,plan):
        version=db.get(RecipeVersion,meal.recipe_version_id) if meal.recipe_version_id else None
        meals.append(MealView(id=meal.id,event_id=meal.event_id,local_date=meal.local_date,slot=meal.slot,production_id=meal.production_id,recipe_version_id=meal.recipe_version_id,
            manual_title=meal.manual_title,title=version.title if version else meal.manual_title,locked=meal.locked,
            diners=[DinerView(membership_id=diner.membership_id,guest_key=diner.guest_key,portions=decimal_string(diner.portions)) for diner in diners_for(db,meal)]))
    if plan.confirmed_snapshot is not None:
        productions=[ProductionView.model_validate(item) for item in plan.confirmed_snapshot['productions']]
        conflicts=[PlanConflict.model_validate(item) for item in plan.confirmed_snapshot['conflicts']]
        delta=plan.confirmed_snapshot['demand_delta']
    else:
        productions,conflicts,delta=calculate(db,plan)
    consumption=[as_demand(db,meal) for meal in meals_for(db,plan)]
    return PlanView(total_servings=decimal_string(demand.weekly_demand(consumption,plan.week_start)),
        daily_servings={day.isoformat():decimal_string(amount) for day,amount in demand.daily_demand(consumption).items()},id=plan.id,revision=plan.revision,input_revision=plan.input_revision,week_start=plan.week_start,state=plan.state,
        based_on_plan_id=plan.based_on_plan_id,round_id=plan.round_id,meals=meals,productions=productions,conflicts=conflicts,demand_delta=operation_delta if operation_delta is not None else delta)


def check_input(db,plan,body):
    if not 0<=(body.local_date-plan.week_start).days<7:
        fail(422,'MEAL_OUTSIDE_WEEK','Consumption must belong to the selected week.')
    members={diner.membership_id for diner in body.diners if diner.membership_id}
    active=set(db.scalars(select(Membership.id).where(Membership.household_id==plan.household_id,Membership.id.in_(members),Membership.left_at.is_(None))))
    if members!=active:
        fail(404,'NOT_FOUND','An active household diner was not found.')
    if body.recipe_version_id and not db.scalar(select(RecipeVersion.id).where(RecipeVersion.household_id==plan.household_id,RecipeVersion.id==body.recipe_version_id)):
        fail(404,'NOT_FOUND','The recipe version was not found.')


def apply_meals(db,plan,inputs,now,existing=None):
    existing=existing or {}
    groups={}
    for body in inputs:
        check_input(db,plan,body)
        if body.id and body.id not in existing:
            fail(404,'NOT_FOUND','The meal was not found in this plan.')
        if body.production_key:
            identity=(body.recipe_version_id,body.manual_title)
            if body.production_key in groups and groups[body.production_key]!=identity:
                fail(422,'PRODUCTION_RECIPE_CONFLICT','One production must have one recipe version or manual meal.')
            groups[body.production_key]=identity
    production_by_key={}
    for key,(version_id,title) in groups.items():
        portions=sum((Decimal(diner.portions) for body in inputs if body.production_key==key for diner in body.diners),Decimal(0))
        if portions==0:continue
        if portions>=Decimal('10000000000'):
            fail(422,'PRODUCTION_QUANTITY_LIMIT','Production exceeds the supported quantity.')
        production=Production(household_id=plan.household_id,recipe_version_id=version_id,manual_title=title,yield_portions=portions,updated_at=now)
        db.add(production);db.flush();production_by_key[key]=production
    for body in inputs:
        meal=existing.get(body.id)
        if meal:
            from app.modules.planner.actual_models import MealConsumption, MealOutcome
            recorded = db.scalar(select(MealConsumption.id).where(MealConsumption.household_id==plan.household_id,MealConsumption.event_id==meal.event_id).limit(1)) or db.scalar(select(MealOutcome.id).where(MealOutcome.household_id==plan.household_id,MealOutcome.event_id==meal.event_id).limit(1))
            if recorded and (body.production_id!=meal.production_id or body.recipe_version_id!=meal.recipe_version_id or body.manual_title!=meal.manual_title or body.local_date!=meal.local_date or body.slot!=meal.slot):
                fail(409,'ACTUAL_MEAL_IDENTITY_IMMUTABLE','Keep the recorded meal identity or add a new meal event.')
        if meal:
            for diner in diners_for(db,meal):db.delete(diner)
            db.flush()
        if not body.diners:
            if meal:db.delete(meal)
            continue
        if body.production_id:
            production=db.scalar(select(Production).where(Production.household_id==plan.household_id,Production.id==body.production_id))
            if production is None:
                fail(404,'NOT_FOUND','The production was not found.')
            if (production.recipe_version_id,production.manual_title)!=(body.recipe_version_id,body.manual_title):
                fail(422,'PRODUCTION_RECIPE_CONFLICT','The production has another source.')
        else:
            production=production_by_key[body.production_key]
        if meal is None:
            event=MealEvent(household_id=plan.household_id,updated_at=now)
            db.add(event);db.flush()
            meal=PlannedMeal(event_id=event.id,household_id=plan.household_id,plan_id=plan.id,updated_at=now)
            db.add(meal)
        else:meal.revision+=1;meal.updated_at=now
        meal.local_date=body.local_date;meal.slot=body.slot;meal.recipe_version_id=body.recipe_version_id
        meal.manual_title=body.manual_title
        if 'locked' in body.model_fields_set or meal.locked is None:meal.locked=body.locked
        meal.production_id=production.id
        db.flush()
        for diner in body.diners:
            db.add(MealDiner(household_id=plan.household_id,meal_id=meal.id,membership_id=diner.membership_id,guest_key=diner.guest_key,portions=Decimal(diner.portions),updated_at=now))
    db.flush()


def create(db,context,body,now):
    if any(meal.id is not None for meal in body.meals):
        fail(422,'INVALID_INPUT','New meals cannot reference existing meal IDs.')
    if body.round_id:
        record=db.scalar(select(Round).where(Round.household_id==context.household.id,Round.id==body.round_id))
        if record is None:fail(404,'NOT_FOUND','The round was not found.')
        if record.week_start!=body.week_start:fail(422,'ROUND_WEEK_CONFLICT','Round and plan must belong to the same week.')
    plan=Plan(household_id=context.household.id,week_start=body.week_start,round_id=body.round_id,updated_at=now)
    db.add(plan);db.flush();apply_meals(db,plan,body.meals,now)
    return view(db,plan)


def clone(db,plan,now):
    draft=Plan(household_id=plan.household_id,week_start=plan.week_start,variant=plan.variant,round_id=plan.round_id,
               based_on_plan_id=plan.id,input_revision=plan.input_revision,updated_at=now)
    db.add(draft);db.flush();mapping={}
    for meal in meals_for(db,plan):
        copied=PlannedMeal(event_id=meal.event_id,household_id=plan.household_id,plan_id=draft.id,local_date=meal.local_date,slot=meal.slot,
            recipe_version_id=meal.recipe_version_id,manual_title=meal.manual_title,locked=meal.locked,production_id=meal.production_id,updated_at=now)
        db.add(copied);db.flush();mapping[meal.id]=copied
        for diner in diners_for(db,meal):
            db.add(MealDiner(household_id=plan.household_id,meal_id=copied.id,membership_id=diner.membership_id,guest_key=diner.guest_key,portions=diner.portions,updated_at=now))
    db.flush()
    return draft,mapping


def patch(db,plan,body,now):
    if plan.revision!=body.expected_revision:
        fail(409,'STALE_REVISION','Reload the plan before applying changes.',params={'current_revision':plan.revision})
    if plan.state=='superseded':fail(409,'PLAN_SUPERSEDED','Create changes from the current plan.')
    before={str(item.production_id):Decimal(item.servings) for item in calculate(db,plan)[0]}
    existing={meal.id:meal for meal in meals_for(db,plan)}
    requested=set(body.removed_meal_ids)|set(body.locks)|{meal.id for meal in body.meals if meal.id}
    if not requested<=existing.keys():fail(404,'NOT_FOUND','A meal was not found in this plan.')
    for meal_id in body.removed_meal_ids:
        if existing[meal_id].locked and body.locks.get(meal_id) is not False:
            fail(409,'LOCK_CONFLICT','Unlock the meal before removing it.')
    for item in body.meals:
        prior=existing.get(item.id)
        if prior and prior.locked and body.locks.get(item.id) is not False and not ('locked' in item.model_fields_set and not item.locked) and (item.recipe_version_id!=prior.recipe_version_id or item.manual_title!=prior.manual_title or item.production_id!=prior.production_id or item.local_date!=prior.local_date or item.slot!=prior.slot or not item.diners):
            fail(409,'LOCK_CONFLICT','Unlock the meal before changing its assignment.')
    if plan.state=='confirmed':plan,existing=clone(db,plan,now)
    for meal_id,locked in body.locks.items():
        existing[meal_id].locked=locked;existing[meal_id].revision+=1;existing[meal_id].updated_at=now
    for meal_id in body.removed_meal_ids:
        for diner in diners_for(db,existing[meal_id]):db.delete(diner)
        db.delete(existing[meal_id])
    apply_meals(db,plan,body.meals,now,existing)
    for meal_id,locked in body.locks.items():
        if meal_id not in body.removed_meal_ids:existing[meal_id].locked=locked
    plan.revision+=1;plan.input_revision+=1;plan.updated_at=now;db.flush()
    after={str(item.production_id):Decimal(item.servings) for item in calculate(db,plan)[0]}
    delta={key:decimal_string(after.get(key,Decimal(0))-before.get(key,Decimal(0))) for key in sorted(before.keys()|after.keys())}
    return view(db,plan,delta)


def confirm(db,plan,body,now):
    if plan.revision!=body.expected_revision:
        fail(409,'STALE_REVISION','Reload the plan before confirmation.',params={'current_revision':plan.revision})
    if plan.state!='draft':fail(409,'PLAN_NOT_DRAFT','Only a draft can be confirmed.')
    productions,conflicts,delta=calculate(db,plan)
    blocking=[conflict for conflict in conflicts if conflict.severity=='error']
    if blocking:fail(409,'PLAN_CONFLICT','Resolve the visible plan conflicts before confirmation.',params={'count':len(blocking)})
    for old in db.scalars(select(Plan).where(Plan.household_id==plan.household_id,Plan.week_start==plan.week_start,Plan.state=='confirmed')):
        old.state='superseded';old.revision+=1;old.updated_at=now
    db.flush()
    for item in productions:
        if Decimal(item.servings)>0:
            production=db.get(Production,item.production_id)
            production.yield_portions=Decimal(item.servings);production.revision+=1;production.updated_at=now
    plan.confirmed_snapshot={'productions':[item.model_dump(mode='json') for item in productions],
        'conflicts':[item.model_dump(mode='json') for item in conflicts],'demand_delta':delta}
    plan.state='confirmed';plan.revision+=1;plan.updated_at=now;db.flush()
    return view(db,plan)

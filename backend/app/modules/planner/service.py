"""Household-scoped unchecked alternatives; never reserve stock in a preview."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, localcontext
import hashlib
import json
from types import SimpleNamespace
from uuid import UUID, NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import select, func, or_

from app.core.errors import fail
from app.modules.accounts.models import Membership
from app.modules.inventory.quantities import Quantity
from app.modules.inventory.service import scoped, touch
from app.modules.nutrition.models import NutrientProfile, NutritionSettings, RecipeNutritionPreference
from app.modules.plans import service as plans
from app.modules.plans.models import Plan, Production
from app.modules.plans.schemas import PlanPatch
from app.modules.recipes.models import Recipe, RecipeFacts, RecipeOverride, RecipeVersion
from app.modules.recipes.nutrition import decimal_string as ds
from app.modules.rounds.models import Round, RoundRecipe, Vote
from app.modules.rounds.matching import evaluate
from app.modules.rounds.service import voters
from app.modules.shopping import engine, service as shopping
from app.modules.shopping.calculations import round_purchase
from app.modules.shopping.models import ShoppingItem
from . import metrics as inputs_for_metrics, scoring
from .models import PlanVariant
from .schemas import PurchaseDelta, VariantConflict, VariantMeal, VariantResult, VariantView
from app.modules.recipes.facts import for_recipes as facts_by_recipe
from .search import Candidate, Slot, enumerate_assignments


def digest(db, household, request):
    from .cooking import digest as cooking_digest
    parts = [('cooking_inputs', cooking_digest(db, household)), ('planner_version', 'reference-5'), ('production_inputs', engine.input_digest(db, household)),
             ('request', request.model_dump(mode='json'))]
    from app.modules.inventory.models import ComponentInput, ComponentVersion, IngredientPerishability, RecipeComponent
    from app.modules.nutrition.models import RecipeIngredient
    for model in (Membership, Round, NutrientProfile, NutritionSettings, RecipeNutritionPreference,
                  RecipeIngredient, RecipeComponent, ComponentVersion, ComponentInput, IngredientPerishability, RecipeFacts):
        parts.append((model.__tablename__, sorted((str(id), revision) for id, revision in db.execute(
            select(model.id, model.revision).where(model.household_id == household.id)))))
    # Only explicitly shared targets may influence ranking; private rows never enter the digest.
    from app.modules.nutrition.models import NutritionTarget
    parts.append(('shared_targets', sorted((str(row.membership_id), row.revision) for row in db.scalars(
        select(NutritionTarget).where(NutritionTarget.household_id == household.id, NutritionTarget.share_with_planner.is_(True))))))
    parts.append(('purchase_credit', sorted((str(row.id), row.revision) for row in db.scalars(
        select(ShoppingItem).where(ShoppingItem.household_id == household.id)))))
    return hashlib.sha256(json.dumps(parts, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


@dataclass
class Inputs:
    own: list
    external: list
    diners: dict
    productions: dict
    groups: dict
    external_ids: set


def read_inputs(db, household_id, plan):
    own = plans.meals_for(db, plan)
    plan_weeks = {id: week for id, week in db.execute(select(Plan.id, Plan.week_start).where(Plan.household_id == household_id))}
    external = [meal for meal in plans.active_confirmed_meals(db, household_id) if plan_weeks[meal.plan_id] != plan.week_start]
    diners = {meal.id: tuple(plans.diners_for(db, meal)) for meal in (*own, *external)}
    groups = defaultdict(list)
    for meal in own:
        if diners[meal.id]:
            groups[meal.production_id].append(meal)
    productions = {id: db.get(Production, id) for id in {meal.production_id for meal in (*own, *external)}}
    return Inputs(own, external, diners, productions, groups, {meal.production_id for meal in external})


def candidates(db, plan, inputs, work_limit):
    if plan.round_id is None:
        return (), {}, [VariantConflict(code='NEEDS_REVIEW', params={'reason': 'ROUND_REQUIRED'})]
    record = scoped(db, Round, plan.household_id, plan.round_id)
    eligible = voters(db, record)
    recipe_count = db.scalar(select(func.count()).select_from(RoundRecipe).where(
        RoundRecipe.household_id == plan.household_id, RoundRecipe.round_id == record.id))
    cast = db.scalar(select(func.count()).select_from(Vote).where(Vote.household_id == plan.household_id,
        Vote.round_id == record.id, Vote.membership_id.in_(eligible)))
    # This gate is before all candidate filtering/counting/ranking. Otherwise a
    # hidden veto could be inferred from a missing candidate or an impossible lock.
    if cast != len(eligible)*recipe_count:
        return (), {}, [VariantConflict(code='ROUND_INCOMPLETE')]
    inactive = set(db.scalars(select(Membership.id).where(Membership.household_id == plan.household_id, Membership.left_at.is_not(None))))
    if any(diner.membership_id in inactive for meal in inputs.own for diner in inputs.diners[meal.id]):
        return (), {}, [VariantConflict(code='DINER_INACTIVE')]
    entries = db.execute(select(RoundRecipe, Recipe, RecipeVersion).join(Recipe,
        (Recipe.household_id == RoundRecipe.household_id) & (Recipe.id == RoundRecipe.recipe_id)).join(RecipeVersion,
        (RecipeVersion.household_id == RoundRecipe.household_id) & (RecipeVersion.id == RoundRecipe.version_id)).where(
            RoundRecipe.household_id == plan.household_id, RoundRecipe.round_id == record.id).order_by(RoundRecipe.version_id)).all()
    by_version = {entry.version_id: (entry, recipe, version) for entry, recipe, version in entries}
    overrides = {row.recipe_id: row for row in db.scalars(select(RecipeOverride).where(
        RecipeOverride.household_id == plan.household_id, RecipeOverride.field == 'servings'))}
    known_facts = facts_by_recipe(db, plan.household_id, [(recipe, version) for _, recipe, version in entries])
    external_by_production = defaultdict(list)
    for meal in inputs.external:
        external_by_production[meal.production_id].append(meal)
    prepared, required_voters, work = [], defaultdict(set), 0
    for production_id, meals in sorted(inputs.groups.items()):
        production = inputs.productions[production_id]
        all_meals = [*meals, *external_by_production[production_id]]
        voting = {diner.membership_id for meal in all_meals for diner in inputs.diners[meal.id] if diner.membership_id in eligible}
        fixed = any(meal.locked for meal in meals) or production_id in inputs.external_ids
        locked = str(production.recipe_version_id) if fixed and production.recipe_version_id else None
        possible = [by_version[production.recipe_version_id]] if fixed and production.recipe_version_id in by_version else [] if fixed else [
            # A cake never replaces dinner. The current choice stays possible because a person made it.
            entry for entry in entries if entry[0].version_id == production.recipe_version_id or all(known_facts[entry[1].id].fits(meal.slot) for meal in meals)]
        if production.manual_title:
            possible = []
        work += max(1, len(voting))*max(1, len(possible))
        if work > work_limit:
            return (), {}, [VariantConflict(code='SEARCH_LIMIT')]
        for entry, _, _ in possible:
            required_voters[entry.recipe_id].update(voting)
        prepared.append((production_id, meals, production, voting, locked, possible))
    predicates = [(Vote.recipe_id == recipe_id) & Vote.membership_id.in_(members)
                  for recipe_id, members in required_voters.items() if members]
    # Count completion without loading individual choices, then load only the
    # bounded candidate/diner pairs actually needed for this comparison.
    selected_votes = db.scalars(select(Vote).where(Vote.household_id == plan.household_id,
                     Vote.round_id == record.id, or_(*predicates))).all() if predicates else []
    votes_by_recipe = defaultdict(dict)
    for vote in selected_votes:
        votes_by_recipe[vote.recipe_id][vote.membership_id] = vote.choice
    choices, facts = [], {}
    for production_id, meals, production, voting, locked, possible in prepared:
        known = []
        if production.manual_title:
            # Keep explicit manual production unchanged, with unknown nutrition,
            # shopping and scheduling; it never becomes a fabricated recipe.
            manual_id = 'manual:'+str(production_id)
            known, locked = [Candidate(manual_id)], manual_id
            facts[(str(production_id), manual_id)] = None
        for entry, recipe, version in possible:
            if recipe.archived_at is not None or plans.effective_base(db, version, overrides) is None:
                continue
            result = evaluate(voting, votes_by_recipe[recipe.id])
            if result.status != 'matched':
                continue
            candidate = Candidate(str(version.id), result.score)
            known.append(candidate)
            facts[(str(production_id), candidate.id)] = version
        choices.append(Slot(str(production_id), min(meal.local_date for meal in meals),
                            min(meal.slot for meal in meals), tuple(known), locked))
    return tuple(choices), facts, []


class MetricFacts:
    """Reviewed per-candidate facts read once, then evaluated for each assignment."""

    def __init__(self, db, household, plan, inputs, facts):
        from datetime import datetime, time, timedelta
        from zoneinfo import ZoneInfo
        from app.modules.nutrition.effective import recipe_nutrition
        from app.modules.nutrition.models import NutritionTarget
        from app.modules.nutrition.weekly import serving_values
        from . import cooking, cooking_models as cm, cooking_schemas as cs
        self.meals = [inputs_for_metrics.PlannedMeal(meal.local_date, meal.slot, str(meal.production_id), tuple(
            (str(diner.membership_id) if diner.membership_id else None, diner.portions) for diner in inputs.diners[meal.id]))
            for meal in inputs.own if inputs.diners[meal.id]]
        self.serving, self.cuisines, self.labor = {}, {}, {}
        for version in {version.id: version for version in facts.values() if version is not None}.values():
            key = str(version.id)
            self.serving[key] = serving_values(recipe_nutrition(db, db.get(Recipe, version.recipe_id), version)[0])
            row = cooking.workflow(db, household.id, version.id)
            reviewed = row is not None and row.reviewed and row.source_digest == cooking.workflow_basis(db, household.id, version.id)
            self.cuisines[key] = tuple(row.cuisines) if reviewed and row.cuisines else None
            self.labor[key] = (row.batch_servings, sum(step['duration_minutes']*step['active_cooks'] for step in row.steps)) if reviewed else None
        self.reuse_facts, self.waste_facts = {}, {}
        conversions = engine.conversions_for(db, household.id)
        for version in {version.id: version for version in facts.values() if version is not None}.values():
            self.reuse_facts[str(version.id)], self.waste_facts[str(version.id)] = self.recipe_facts(db, household, version, conversions)
        members = {UUID(member) for meal in self.meals for member, _ in meal.diners if member}
        shared = db.scalars(select(NutritionTarget).where(NutritionTarget.household_id == household.id,
            NutritionTarget.share_with_planner.is_(True), NutritionTarget.membership_id.in_(members))).all() if members else []
        self.targets = {str(row.membership_id): inputs_for_metrics.Target(row.protein_g, row.fibre_g) for row in shared}
        zone = ZoneInfo(household.timezone)
        start = datetime.combine(plan.week_start, time.min, tzinfo=zone)
        end = datetime.combine(plan.week_start+timedelta(days=7), time.min, tzinfo=zone)
        active = set(db.scalars(select(Membership.id).where(Membership.household_id == household.id, Membership.left_at.is_(None))))
        cooks = [[(window.start, window.end) for window in (cs.TimeWindow.model_validate(raw) for raw in row.windows)]
                 for row in db.scalars(select(cm.CookAvailability).where(cm.CookAvailability.household_id == household.id))
                 if row.membership_id is None or row.membership_id in active]
        self.available = inputs_for_metrics.available_person_minutes(cooks, start, end)

    @staticmethod
    def recipe_facts(db, household, version, conversions):
        """Reviewed component and perishable facts of one recipe version; None when any needed fact is unreviewed."""
        from app.modules.inventory import allocation as stock, models as im
        from app.modules.inventory.quantities import Quantity, convert
        from app.modules.nutrition.models import Ingredient, RecipeIngredient
        from . import cooking
        base = plans.effective_base(db, version)
        if base is None or base <= 0:
            return None, None
        lines = db.scalars(select(RecipeIngredient).where(RecipeIngredient.household_id == household.id,
                           RecipeIngredient.recipe_version_id == version.id).order_by(RecipeIngredient.position)).all()
        references = {row.source_line_id: row for row in db.scalars(select(im.RecipeComponent).where(
            im.RecipeComponent.household_id == household.id, im.RecipeComponent.recipe_version_id == version.id))}
        shelf = {row.ingredient_id: row for row in db.scalars(select(im.IngredientPerishability).where(im.IngredientPerishability.household_id == household.id))}
        components, perishables, reuse_ok, waste_ok = [], [], True, True

        def perishable(ingredient, quantity, unit, scale=Decimal(1)):
            nonlocal waste_ok
            rule = shelf.get(ingredient.id) if ingredient is not None else None
            if rule is None or ingredient.state == 'unknown':
                waste_ok = False
            elif not rule.perishable:
                perishables.append(inputs_for_metrics.PerishableUse(str(ingredient.id), None, None))
            else:
                grams = None
                if quantity is not None and unit:
                    converted = convert(Quantity(quantity*scale, unit), 'g', conversions.get(stock.StockKey('ingredient', str(ingredient.id), ingredient.state)))
                    grams = converted.value if converted is not None else None
                perishables.append(inputs_for_metrics.PerishableUse(str(ingredient.id), grams, rule.shelf_life_days))

        for line in lines:
            ref = references.get(line.id)
            if ref is None:
                if not (line.purchase_confirmed and line.purchase_qty is not None and line.purchase_unit):
                    waste_ok = False
                    continue
                perishable(db.get(Ingredient, line.ingredient_id) if line.ingredient_id else None, line.purchase_qty, line.purchase_unit)
                continue
            definition = db.get(im.ComponentVersion, ref.component_version_id)
            amount = convert(Quantity(ref.output_quantity, ref.unit), definition.unit) if ref.confirmed else None
            row = cooking.component_workflow(db, household.id, definition.id)
            if amount is None or row is None or not row.reviewed or row.source_digest != cooking.component_basis(db, household.id, definition.id):
                reuse_ok = waste_ok = False
                continue
            components.append(inputs_for_metrics.ComponentUse(str(definition.id), amount.value, definition.output_quantity, definition.reuse_confirmed, len(row.steps)))
            scale = amount.value/definition.output_quantity
            for source in db.scalars(select(im.ComponentInput).where(im.ComponentInput.household_id == household.id,
                                     im.ComponentInput.component_version_id == definition.id).order_by(im.ComponentInput.id)):
                if not source.confirmed or source.ingredient_id is None:
                    waste_ok = False
                    continue
                perishable(db.get(Ingredient, source.ingredient_id), source.purchase_qty, source.unit, scale)
        return (inputs_for_metrics.RecipeFacts(base, tuple(components), ()) if reuse_ok else None,
                inputs_for_metrics.RecipeFacts(base, (), tuple(perishables)) if waste_ok else None)

    def evaluate(self, selected):
        days = inputs_for_metrics.person_days(self.meals, selected, self.serving, self.targets)
        variety = inputs_for_metrics.variety_inputs(self.meals, selected, self.cuisines)
        minutes = inputs_for_metrics.active_person_minutes(self.meals, selected, self.labor)
        return {'nutrition': scoring.nutrition(days) if days else None,
                'variety': scoring.variety(*variety) if variety else None,
                'time': scoring.time_score(minutes, self.available),
                'reuse': scoring.reuse(*saved) if (saved := inputs_for_metrics.reuse_inputs(self.meals, selected, self.reuse_facts)) else None,
                'waste': scoring.waste(*lost) if (lost := inputs_for_metrics.waste_inputs(self.meals, selected, self.waste_facts)) else None}

    @property
    def reasons(self):
        return {'nutrition': 'SHARED_TARGETS_NOT_SHARED' if not self.targets else 'SHARED_TARGET_COVERAGE_UNKNOWN',
                'reuse': 'REUSE_FACTS_UNKNOWN', 'waste': 'PERISHABLE_FACTS_UNKNOWN'}


def proposal(inputs, assignment, plan, digest_value):
    selected = dict(assignment.choices)
    own, productions, diners, reviewed = [], {}, {}, set()
    payload = []
    for meal in inputs.own:
        original = inputs.productions[meal.production_id]
        choice = selected[str(meal.production_id)]
        version_id = None if choice.startswith('manual:') else UUID(choice)
        changed = version_id != original.recipe_version_id
        candidate_id = uuid5(NAMESPACE_URL, f'mise-production:{digest_value}:{meal.production_id}:{choice}') if changed else meal.production_id
        virtual_id = uuid5(NAMESPACE_URL, f'mise-meal:{digest_value}:{meal.id}') if plan.state == 'confirmed' else meal.id
        row = SimpleNamespace(id=virtual_id, event_id=meal.event_id, plan_id=plan.id, local_date=meal.local_date, slot=meal.slot,
                              production_id=candidate_id, recipe_version_id=version_id, manual_title=original.manual_title if version_id is None else None, locked=meal.locked)
        own.append(row)
        diners[row.id] = inputs.diners[meal.id]
        productions[candidate_id] = SimpleNamespace(recipe_version_id=version_id, planned_at=None if changed else original.planned_at)
        if meal.production_id not in inputs.external_ids:
            reviewed.add(candidate_id)
        source = {'production_key': 'variant-'+str(meal.production_id)} if changed else {'production_id': str(meal.production_id)}
        payload.append({'id': str(meal.id), 'local_date': meal.local_date.isoformat(), 'slot': meal.slot,
                        'recipe_version_id': str(version_id) if version_id else None, 'manual_title': row.manual_title,
                        'locked': meal.locked, **source, 'diners': [
                            {'membership_id': str(diner.membership_id) if diner.membership_id else None,
                             'guest_key': diner.guest_key, 'portions': ds(diner.portions)} for diner in inputs.diners[meal.id]]})
    return engine.ProposedProduction(tuple([*inputs.external, *own]), productions, diners, frozenset(reviewed)), payload


def purchase_amounts(db, household, calculated):
    row = shopping.get_list(db, household.id)
    _, products, conversions = shopping.purchase_options(db, household.id, row.store_id if row else None)
    credits = {(str(item.ingredient_id), item.unit): item.purchased_qty for item in db.scalars(
        select(ShoppingItem).where(ShoppingItem.household_id == household.id, ShoppingItem.manual.is_(False)))}
    values = {}
    for group in calculated.groups:
        product = products.get(UUID(group.key.identity))
        package = Quantity(product.package_qty, product.package_unit) if product and product.package_qty is not None else None
        amount = max(Decimal(0), group.required.value-credits.get((group.key.identity, group.required.unit), Decimal(0)))
        values[(group.key.identity, group.required.unit)] = round_purchase(Quantity(amount, group.required.unit), package, conversions.get(group.key)).purchase.value
    return values


def purchase_comparison(db, household, proposed, baseline):
    if baseline is None:
        return None, [VariantConflict(code='NEEDS_REVIEW', params={'reason': 'PURCHASE_BASELINE_UNKNOWN'})]
    try:
        calculated = engine.calculate(db, household, proposed)
        after = purchase_amounts(db, household, calculated)
        conflicts = [VariantConflict(code=item.code, production_id=item.production_id, params=item.params) for item in calculated.conflicts]
        if calculated.conflicts or baseline[1]:
            return None, conflicts or [VariantConflict(code='NEEDS_REVIEW', params={'reason': 'PURCHASE_BASELINE_UNKNOWN'})]
        before = baseline[0]
        from app.modules.nutrition.models import Ingredient
        return [PurchaseDelta(ingredient_id=identity, label=db.get(Ingredient, UUID(identity)).canonical_name,
                unit=unit, before=ds(before.get((identity, unit), Decimal(0))), after=ds(after.get((identity, unit), Decimal(0))),
                delta=ds(after.get((identity, unit), Decimal(0))-before.get((identity, unit), Decimal(0))))
                for identity, unit in sorted(set(before)|set(after))], conflicts
    except HTTPException as error:
        if error.status_code != 409:
            raise
        return None, [VariantConflict(code=error.detail['code'])]
    except engine.stock.InventoryConflict as error:
        return None, [VariantConflict(code=error.code)]


def generate(db, context, plan_id, request, now):
    household = context.household
    plan = plans.get_plan(db, household.id, plan_id)
    if plan.revision != request.expected_revision:
        fail(409, 'STALE_REVISION', 'Reload the plan before comparing alternatives.')
    if plan.state == 'superseded':
        fail(409, 'PLAN_SUPERSEDED', 'Compare alternatives from a current plan.')
    try:
        for mode in request.modes:
            scoring.weights(mode, request.weights)
    except ValueError:
        fail(422, 'INVALID_PLANNING_WEIGHTS', 'Use known nonnegative weights with at least one enabled metric.')
    input_digest = digest(db, household, request)
    inputs = read_inputs(db, household.id, plan)
    slots, facts, conflicts = candidates(db, plan, inputs, request.node_limit)
    if conflicts:
        return VariantResult(plan_id=plan.id, plan_revision=plan.revision, input_digest=input_digest, search_complete=not any(item.code == 'SEARCH_LIMIT' for item in conflicts),
                             visited_nodes=0, assignments_count=0, alternatives=[], conflicts=conflicts)
    # Enough different matches: never serve the same dish twice in one week. Otherwise allow repeats.
    varied = len({candidate.id for slot in slots for candidate in slot.candidates}) > len(slots)
    found = enumerate_assignments(slots, node_limit=request.node_limit, distinct=varied)
    if varied and not found.assignments and found.complete and not found.conflicts:
        found = enumerate_assignments(slots, node_limit=request.node_limit)
    bound = MetricFacts(db, household, plan, inputs, facts) if found.assignments else None
    values, stable, assignments = {}, {}, {}
    preferences_by_slot = {slot.id: {candidate.id: candidate.preference for candidate in slot.candidates} for slot in slots}
    for assignment in found.assignments:
        key = '|'.join(slot+':'+choice for slot, choice in assignment.choices)
        selected = dict(assignment.choices)
        preferences = tuple(preferences_by_slot[slot.id][selected[slot.id]] for slot in slots)
        # These source records know match scores. Imported prep/cook durations do
        # not establish active labor, cuisine, saved operations or safe shelf life.
        # The validated scheduling facts in the cooking workflow supply those inputs.
        metrics = {name: None for name in scoring.METRICS}
        metrics['preference'] = scoring.preference(preferences)
        metrics.update(bound.evaluate(selected))
        values[key], stable[key], assignments[key] = metrics, assignment.choices, assignment
    ordered, used = [], set()
    rankings = {mode: scoring.compare(values, mode, request.weights, stable_keys=stable) for mode in request.modes}
    # Give each requested mode its best still-distinct assignment, then fill
    # remaining places. A mode never duplicates a meal plan just to change a label.
    offsets = {mode: 0 for mode in request.modes}
    while len(ordered) < min(3, len(values)):
        for mode in request.modes:
            ranked = rankings[mode]
            while offsets[mode] < len(ranked) and ranked[offsets[mode]].id in used:
                offsets[mode] += 1
            if offsets[mode] < len(ranked):
                choice = ranked[offsets[mode]]
                offsets[mode] += 1
                used.add(choice.id)
                ordered.append((mode, choice))
            if len(ordered) == min(3, len(values)):
                break
    try:
        baseline_calculation = engine.calculate(db, household)
        baseline = (purchase_amounts(db, household, baseline_calculation), baseline_calculation.conflicts)
    except HTTPException as error:
        if error.status_code != 409:
            raise
        baseline = None
    except engine.stock.InventoryConflict:
        baseline = None
    alternatives = []
    for mode, ranked in ordered:
        assignment = assignments[ranked.id]
        variant_id = uuid5(NAMESPACE_URL, f'mise-variant:{household.id}:{plan.id}:{input_digest}:{mode}:{ranked.id}')
        existing = db.get(PlanVariant, variant_id)
        if existing:
            alternatives.append(VariantView.model_validate(existing.result))
            continue
        proposed, payload = proposal(inputs, assignment, plan, input_digest)
        with localcontext() as precision:
            precision.prec = 40
            deltas, purchase_conflicts = purchase_comparison(db, household, proposed, baseline)
        meals = []
        selected = dict(assignment.choices)
        for meal, body in zip(inputs.own, payload, strict=True):
            version = facts[(str(meal.production_id), selected[str(meal.production_id)])]
            meals.append(VariantMeal(meal_id=meal.id, local_date=meal.local_date, slot=meal.slot,
                         source_production_id=meal.production_id, production_id=body.get('production_id'), production_key=body.get('production_key'), recipe_version_id=version.id if version else None,
                         title=version.title if version else body['manual_title'], locked=meal.locked, diners=body['diners']))
        result = VariantView(id=variant_id, mode=mode, score=ds(ranked.score), metrics={name: ds(value) for name, value in values[ranked.id].items()},
                             included_metrics=list(ranked.included), omitted_metrics=list(ranked.omitted),
                             metric_reasons={name: 'METRIC_DISABLED' if scoring.weights(mode, request.weights)[name] == 0 else 'PREFERENCE_UNKNOWN' if name == 'preference' else bound.reasons.get(name) or ('SCHEDULE_FACTS_UNKNOWN' if name in ('time','reuse','waste') else 'REVIEWED_CUISINES_UNKNOWN') for name in ranked.omitted},
                             meals=meals, purchase_deltas=deltas,
                             conflicts=[VariantConflict(code='SCHEDULE_UNCHECKED'), VariantConflict(code='ALLERGENS_UNREVIEWED'), *[VariantConflict(code='SHARED_PRODUCTION_FIXED', production_id=id) for id in sorted(inputs.external_ids & inputs.groups.keys())], *purchase_conflicts])
        db.add(PlanVariant(id=variant_id, household_id=household.id, plan_id=plan.id, source_revision=plan.revision,
                           input_digest=input_digest, mode=mode, request_input=request.model_dump(mode='json'), result=result.model_dump(mode='json'), meal_inputs=payload, updated_at=now))
        alternatives.append(result)
    db.flush()
    return VariantResult(plan_id=plan.id, plan_revision=plan.revision, input_digest=input_digest,
                         search_complete=found.complete, visited_nodes=found.visited_nodes, assignments_count=len(found.assignments),
                         alternatives=alternatives, conflicts=[VariantConflict(code=conflict.code, slot_id=UUID(conflict.slot_id) if conflict.slot_id else None) for conflict in found.conflicts])


def apply(db, context, plan_id, variant_id, body, now):
    row = scoped(db, PlanVariant, context.household.id, variant_id)
    if row.plan_id != plan_id:
        fail(404, 'NOT_FOUND', 'The planning alternative was not found.')
    if body.expected_revision != row.source_revision:
        fail(409, 'STALE_REVISION', 'Reload the source plan before applying this alternative.')
    if row.applied_plan_id:
        return plans.view(db, plans.get_plan(db, context.household.id, row.applied_plan_id))
    from .schemas import VariantRequest
    source = plans.get_plan(db, context.household.id, plan_id)
    if source.revision != body.expected_revision or source.state == 'superseded':
        fail(409, 'STALE_REVISION', 'The source plan changed; compare alternatives again.')
    if digest(db, context.household, VariantRequest.model_validate(row.request_input)) != row.input_digest:
        fail(409, 'VARIANT_INPUT_CHANGED', 'Planning inputs changed; compare alternatives again before applying.')
    result = plans.patch(db, source, PlanPatch(expected_revision=source.revision, meals=row.meal_inputs), now)
    db.get(Plan, result.id).variant = row.mode
    row.applied_plan_id = result.id
    touch(row, now)
    db.flush()
    return result

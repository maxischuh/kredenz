"""Read confirmed global production once and retain every unresolved source line."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal, localcontext
import hashlib
import json
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.modules.inventory import allocation as stock
from app.modules.inventory import models as inventory
from app.modules.inventory.quantities import Conversion, Quantity, decimal_context, scaled_shares
from app.modules.nutrition.models import Ingredient, RecipeIngredient
from app.modules.plans.models import Plan, Production, PlanTiming
from app.modules.plans.service import active_confirmed_meals, diners_for, effective_base
from app.modules.recipes.models import Recipe, RecipeOverride, RecipeVersion
from app.modules.recipes.nutrition import decimal_string as ds

from .calculations import ComponentBatch, ComponentInput, expand_components, group_needs
from .models import ProductLocation, Store
from .schemas import ComponentProductionView, ShoppingConflict


def input_digest(db, household):
    parts = [('calculation_version', 'placed-physical-food-5'), ('timezone', household.timezone)]
    # Versions are immutable; every mutable input uses its revision. Derived
    # allocations/list rows are deliberately excluded to keep recomputation stable.
    from app.modules.planner.actual_models import CookingBatch, FinishedFood, MealOutcome, MealConsumption, OutputPlacement
    from app.modules.planner.cooking_models import KitchenStorage
    for model in (OutputPlacement, KitchenStorage, CookingBatch, FinishedFood, MealOutcome, MealConsumption, Plan, PlanTiming, Production, Recipe, RecipeVersion, RecipeOverride, RecipeIngredient, Ingredient,
                  inventory.Component, inventory.ComponentVersion, inventory.ComponentInput, inventory.RecipeComponent,
                  inventory.Lot, inventory.IngredientConversion, Store, ProductLocation):
        parts.append((model.__tablename__, sorted((str(id), revision) for id, revision in db.execute(
            select(model.id, model.revision).where(model.household_id == household.id)))))
    parts.append(('fixed_reservations', sorted((str(row.id), row.revision, row.active) for row in db.scalars(
        select(inventory.Allocation).where(inventory.Allocation.household_id == household.id, inventory.Allocation.manual.is_(True))))))
    return hashlib.sha256(json.dumps(parts, separators=(',', ':')).encode()).hexdigest()


def conversions_for(db, household_id):
    result = {}
    for row in db.scalars(select(inventory.IngredientConversion).where(inventory.IngredientConversion.household_id == household_id)):
        ingredient = db.get(Ingredient, row.ingredient_id)
        result[stock.StockKey('ingredient', str(row.ingredient_id), ingredient.state)] = Conversion(
            Quantity(row.source_qty, row.source_unit), Quantity(row.target_qty, row.target_unit), row.confirmed)
    return result


def lots_for(db, household_id):
    result = []
    for row in db.scalars(select(inventory.Lot).where(inventory.Lot.household_id == household_id,inventory.Lot.quantity > 0)):
        if row.ingredient_id:
            ingredient = db.get(Ingredient, row.ingredient_id)
            key = stock.StockKey('ingredient', str(ingredient.id), ingredient.state)
        else:
            component = db.get(inventory.ComponentVersion, row.component_version_id)
            key = stock.StockKey('component', str(component.id), component.preparation_variant)
        from app.modules.planner import placements
        batch = placements.canonical_lot_batch(db,household_id,row.id) if row.component_version_id else None
        placement = placements.row_for(db,household_id,batch.id) if batch else None
        problem = placements.review_problem(db,batch,row,placement) if batch else None
        available = max(row.available_at,placement.since) if placement else row.available_at
        from app.modules.planner.actual import provenance_flags
        flags = provenance_flags(row.provenance)
        pending_thaw = row.frozen_at is not None and (row.thawed_at is None or row.cooled_at is None or not flags['freezing_suitable'] or not flags['thawing_confirmed'])
        if row.thawed_at is not None:
            available = max(available,row.thawed_at)
        result.append(stock.Lot(str(row.id), key, Quantity(row.quantity, row.unit), available, row.use_by,
                               row.deadline_policy, row.storage_confirmed and problem is None, row.status, row.best_before,pending_thaw))
    return result


@dataclass(frozen=True)
class Calculation:
    groups: tuple
    gross: dict
    allocations: tuple[stock.Allocation, ...]
    conflicts: tuple[ShoppingConflict, ...]
    components: tuple[ComponentProductionView, ...]
    production_ids: tuple[str, ...]
    needs: tuple[stock.Need, ...]


@dataclass(frozen=True)
class ProposedProduction:
    """Explicit candidate inputs for a side-effect-free comparison.

    Callers retain other weeks and supply diners/source records for virtual meals.
    Only newly reviewed own production bases bypass an old confirmation snapshot.
    """
    meals: tuple
    productions: dict
    diners: dict
    reviewed_bases: frozenset


@decimal_context
def calculate(db, household, proposed: ProposedProduction | None = None, *, consumption_windows: dict | None = None):
    meals = proposed.meals if proposed else active_confirmed_meals(db, household.id)
    from app.modules.planner.actual import remaining_meals
    quantities = {}
    for meal in meals:
        diners = proposed.diners[meal.id] if proposed and meal.id in proposed.diners else diners_for(db, meal)
        quantities[meal.id] = sum((diner.portions for diner in diners), Decimal(0))
    fulfillment = remaining_meals(db,household,meals,quantities)
    by_production = defaultdict(list)
    for meal in meals:
        portions = fulfillment.remaining[str(meal.event_id)]
        if portions:
            by_production[meal.production_id].append((meal, portions))
    if consumption_windows is None:
        from app.modules.plans.timing import reviewed_windows
        consumption_windows = reviewed_windows(db, household.id, tuple(meal for entries in by_production.values() for meal, _ in entries))
    event_productions = {str(meal.event_id):meal.production_id for meal in meals}
    actual_conflicts = [ShoppingConflict(code=code,production_id=event_productions[event],source_id=event,lot_id=lot)
        for event,rows in fulfillment.rejected.items() for lot,code in rows]
    direct, conflicts, batch_needs, component_definitions = [], actual_conflicts, defaultdict(list), {}
    zone = ZoneInfo(household.timezone)
    with localcontext() as context:
        context.prec = 40
        for production_id, entries in sorted(by_production.items()):
            entries.sort(key=lambda entry: (entry[0].local_date, entry[0].slot, str(entry[0].id)))
            production = proposed.productions[production_id] if proposed and production_id in proposed.productions else db.get(Production, production_id)
            if not production.recipe_version_id:
                conflicts.append(ShoppingConflict(code='SHOPPING_MANUAL_MEAL', production_id=production_id))
                continue
            version = db.get(RecipeVersion, production.recipe_version_id)
            base = effective_base(db, version)
            accepted = []
            if not proposed or production_id not in proposed.reviewed_bases:
                for meal, _ in entries:
                    plan = db.get(Plan, meal.plan_id)
                    accepted.extend(item['base_servings'] for item in (plan.confirmed_snapshot or {}).get('productions', [])
                                    if item['production_id'] == str(production_id))
            if base is None or any(prior is None or Decimal(prior) != base for prior in accepted):
                conflicts.append(ShoppingConflict(code='SHOPPING_PLAN_BASIS_CHANGED', production_id=production_id))
                continue
            lines = db.scalars(select(RecipeIngredient).where(RecipeIngredient.household_id == household.id,
                              RecipeIngredient.recipe_version_id == version.id).order_by(RecipeIngredient.position)).all()
            if not lines:
                conflicts.append(ShoppingConflict(code='SHOPPING_NO_INGREDIENTS', production_id=production_id))
            references = {row.source_line_id: row for row in db.scalars(select(inventory.RecipeComponent).where(
                inventory.RecipeComponent.household_id == household.id, inventory.RecipeComponent.recipe_version_id == version.id))}
            first = datetime.combine(min(meal.local_date for meal, _ in entries), time.min, zone)
            last = datetime.combine(max(meal.local_date for meal, _ in entries)+timedelta(days=1), time.min, zone)
            # Unknown preparation time does not permit stock appearing after the
            # first consumption day. No arbitrary lunch/dinner time is introduced.
            needed = min(first, production.planned_at) if production.planned_at else first
            if consumption_windows and production_id in consumption_windows:
                needed, last = consumption_windows[production_id]
                stock.aware(needed)
                stock.aware(last)
                if needed >= last:
                    raise stock.InventoryConflict('INVALID_CONSUMPTION_WINDOW')
            for line in lines:
                ref = references.get(line.id)
                ingredient = db.get(Ingredient, line.ingredient_id) if line.ingredient_id else None
                if ref:
                    definition = db.get(inventory.ComponentVersion, ref.component_version_id)
                    valid = ref.confirmed
                    amount, unit = ref.output_quantity, ref.unit
                    key = stock.StockKey('component', str(definition.id), definition.preparation_variant)
                else:
                    valid = line.purchase_confirmed and ingredient is not None and ingredient.state != 'unknown' and line.purchase_qty is not None and bool(line.purchase_unit and line.purchase_unit.strip()) and line.purchase_unit == line.purchase_unit.strip()
                    amount, unit = line.purchase_qty, line.purchase_unit
                    key = stock.StockKey('ingredient', str(ingredient.id), ingredient.state) if ingredient else None
                if not valid:
                    record = db.get(Recipe, version.recipe_id)
                    code = 'SHOPPING_SOURCE_VERSION_CHANGED' if record.current_version_id != version.id else 'SHOPPING_INPUT_UNRESOLVED'
                    conflicts.append(ShoppingConflict(code=code, production_id=production_id, source_id=str(line.id), raw_line=line.raw_line, params={'recipe_id': str(version.recipe_id)}))
                    continue
                shares = scaled_shares(amount, tuple(portions for _, portions in entries), base)
                for (meal, _), share in zip(entries, shares, strict=True):
                    if amount == 0:
                        continue
                    need = stock.Need(f'{production_id}:{getattr(meal, "event_id", meal.id)}:{line.id}', str(production_id), key,
                                      Quantity(share, unit), needed, last, (str(version.recipe_id),),str(meal.event_id))
                    if ref:
                        batch_key = str(definition.id) if definition.reuse_confirmed else f'{definition.id}:{need.id}'
                        batch_needs[batch_key].append(need)
                        component_definitions[batch_key] = definition
                    else:
                        direct.append(need)
    batches = []
    for batch_key, needs in sorted(batch_needs.items()):
        definition = component_definitions[batch_key]
        inputs = []
        for line in db.scalars(select(inventory.ComponentInput).where(inventory.ComponentInput.household_id == household.id,
                              inventory.ComponentInput.component_version_id == definition.id).order_by(inventory.ComponentInput.id)):
            ingredient = db.get(Ingredient, line.ingredient_id) if line.ingredient_id else None
            inputs.append(ComponentInput(str(line.id), stock.StockKey('ingredient', str(ingredient.id), ingredient.state) if ingredient else None,
                          Quantity(line.purchase_qty, line.unit) if line.purchase_qty is not None else None,
                          line.confirmed and ingredient is not None and ingredient.state != 'unknown', line.raw_line))
        batches.append(ComponentBatch(batch_key, str(definition.id), definition.preparation_variant,
                       Quantity(definition.output_quantity, definition.unit), tuple(needs), tuple(inputs), definition.reuse_confirmed))
    lots = lots_for(db, household.id)
    component_lots = [lot for lot in lots if lot.key.kind == 'component']
    fixed = [stock.Reservation(str(row.lot_id), row.need_key, row.quantity) for row in db.scalars(
        select(inventory.Allocation).where(inventory.Allocation.household_id == household.id, inventory.Allocation.active.is_(True), inventory.Allocation.manual.is_(True)))]
    component_lot_ids = {lot.id for lot in component_lots}
    try:
        expanded = expand_components(batches, component_lots, [row for row in fixed if row.lot_id in component_lot_ids])
    except stock.InventoryConflict as exc:
        from app.core.errors import fail
        fail(409, exc.code, 'Review the fixed reservation after demand or storage changed.', params=exc.params)
    conflicts.extend(ShoppingConflict(code=item.code, production_id=item.production_id, source_id=item.source_id, raw_line=item.raw_line) for item in expanded.unresolved)
    all_needs = (*direct, *expanded.ingredients)
    conversions = conversions_for(db, household.id)
    try:
        ingredients = stock.allocate(all_needs, [lot for lot in lots if lot.key.kind == 'ingredient'],
                                     [row for row in fixed if row.lot_id not in component_lot_ids], conversions=conversions)
    except stock.InventoryConflict as exc:
        from app.core.errors import fail
        fail(409, exc.code, 'Review the fixed reservation after demand or storage changed.', params=exc.params)
    needs_by_id = {need.id: need for need in (*all_needs, *(need for batch in batches for need in batch.needs))}
    conflicts.extend(ShoppingConflict(code='RESERVATION_DEMAND_CHANGED', source_id=row.need_id, lot_id=row.lot_id)
                     for row in fixed if row.need_id not in needs_by_id)
    for allocation in (expanded.allocations, ingredients):
        for need_id, rejections in allocation.rejected.items():
            for lot_id, code in rejections:
                conflicts.append(ShoppingConflict(code=code, production_id=needs_by_id[need_id].production_id, source_id=need_id, lot_id=lot_id))
    from dataclasses import replace
    remaining = [replace(need, quantity=ingredients.remaining[need.id]) for need in all_needs]
    gross = {(group.key, group.required.unit): group.required.value for group in group_needs(all_needs, conversions)}
    summaries = []
    for batch in batches:
        from app.modules.inventory.quantities import convert
        total = sum((convert(need.quantity, batch.output.unit).value for need in batch.needs), Decimal(0))
        residual = expanded.residual_batches[batch.id]
        definition = component_definitions[batch.id]
        summaries.append(ComponentProductionView(batch_key=batch.id, component_version_id=batch.version_id,
                         name=db.get(inventory.Component, definition.component_id).name, required_qty=ds(total),
                         stock_qty=ds(total-residual.value), residual_qty=ds(residual.value), unit=batch.output.unit,
                         production_ids=sorted({need.production_id for need in batch.needs})))
    return Calculation(group_needs(remaining, conversions), gross, (*expanded.allocations.allocations, *ingredients.allocations),
                       tuple(conflicts), tuple(summaries), tuple(sorted(str(id) for id in by_production)), tuple(needs_by_id.values()))

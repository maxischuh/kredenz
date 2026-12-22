"""Private definitions and stock writes, serialized by the household dependency."""
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select

from app.core.errors import fail
from app.modules.nutrition.models import Ingredient, NutrientProfile, RecipeIngredient
from app.modules.nutrition.service import ingredient_view, recipe
from app.modules.plans.service import effective_base
from app.modules.plans.models import Production
from app.modules.recipes.models import RecipeVersion
from app.modules.recipes.nutrition import decimal_string as ds

from . import models as m
from .quantities import Conversion, InventoryConflict, Quantity, convert, decimal_context
from app.modules.nutrition.calculations import METRICS
from app.modules.nutrition.components import load_batch
from app.modules.nutrition.schemas import MetricCoverage
from .schemas import ComponentInputView, ComponentNutritionView, ComponentView, ConversionView, LotView, PerishabilityView, PurchaseLineView, RecipePurchaseView, ReservationView


def scoped(db, model, household_id, id):
    row = db.scalar(select(model).where(model.household_id == household_id, model.id == id))
    if row is None:
        fail(404, 'NOT_FOUND', 'The household record was not found.')
    return row


def revision(row, expected):
    if (row.revision if row else 0) != expected:
        fail(409, 'STALE_REVISION', 'Reload the record before saving changes.')


def touch(row, now):
    row.revision += 1
    row.updated_at = now


def create_ingredient(db, household_id, body, now):
    row = Ingredient(household_id=household_id, identity_key='custom:'+str(uuid4()), canonical_name=body.name,
                     state=body.state, category=body.category, default_unit=body.default_unit, updated_at=now)
    db.add(row)
    db.flush()
    return ingredient_view(db, row)


def patch_ingredient(db, household_id, id, body, now):
    row = scoped(db, Ingredient, household_id, id)
    revision(row, body.expected_revision)
    row.category, row.default_unit = body.category, body.default_unit
    touch(row, now)
    db.flush()
    return ingredient_view(db, row)


def conversion_view(row):
    if row is None:
        return None
    return ConversionView(revision=row.revision, source_qty=ds(row.source_qty), source_unit=row.source_unit,
                          target_qty=ds(row.target_qty), target_unit=row.target_unit, confirmed=row.confirmed)


def get_conversion(db, household_id, ingredient_id):
    scoped(db, Ingredient, household_id, ingredient_id)
    return db.scalar(select(m.IngredientConversion).where(m.IngredientConversion.household_id == household_id,
                                                         m.IngredientConversion.ingredient_id == ingredient_id))


def save_conversion(db, household_id, ingredient_id, body, now):
    row = get_conversion(db, household_id, ingredient_id)
    revision(row, body.expected_revision)
    try:
        Conversion(Quantity(Decimal(body.source_qty), body.source_unit), Quantity(Decimal(body.target_qty), body.target_unit), body.confirmed)
    except InventoryConflict as exc:
        fail(422, exc.code, 'Provide a conversion between different unit dimensions.')
    fields = body.model_dump(exclude={'expected_revision'})
    for field in ('source_qty', 'target_qty'):
        fields[field] = Decimal(fields[field])
    if row is None:
        row = m.IngredientConversion(household_id=household_id, ingredient_id=ingredient_id, updated_at=now, **fields)
        db.add(row)
    else:
        for field, value in fields.items():
            setattr(row, field, value)
        touch(row, now)
    db.flush()
    return conversion_view(row)


def get_perishability(db, household_id, ingredient_id):
    scoped(db, Ingredient, household_id, ingredient_id)
    return db.scalar(select(m.IngredientPerishability).where(m.IngredientPerishability.household_id == household_id,
                                                            m.IngredientPerishability.ingredient_id == ingredient_id))


def perishability_view(row):
    if row is None:
        return None
    return PerishabilityView(revision=row.revision, perishable=row.perishable, shelf_life_days=row.shelf_life_days, rule_source=row.rule_source)


def save_perishability(db, household_id, ingredient_id, body, now):
    row = get_perishability(db, household_id, ingredient_id)
    revision(row, body.expected_revision)
    if row is None:
        row = m.IngredientPerishability(household_id=household_id, ingredient_id=ingredient_id, updated_at=now,
                                        perishable=body.perishable, shelf_life_days=body.shelf_life_days, rule_source=body.rule_source)
        db.add(row)
    else:
        row.perishable, row.shelf_life_days, row.rule_source = body.perishable, body.shelf_life_days, body.rule_source
        touch(row, now)
    db.flush()
    return perishability_view(row)


def component_nutrition_view(db, version):
    batch, fingerprint, _ = load_batch(db, version)
    known = [metric for metric in METRICS if batch.totals[metric] is not None]
    return ComponentNutritionView(
        source_version=fingerprint, status='complete' if len(known) == len(METRICS) else 'partial' if known else 'unknown',
        per_batch={metric: ds(batch.totals[metric]) for metric in METRICS},
        per_unit={metric: ds(batch.per_unit(metric)) for metric in METRICS},
        known_per_batch={metric: ds(batch.known_totals[metric]) for metric in METRICS},
        coverage={metric: MetricCoverage(known_inputs=value.known_inputs, total_inputs=value.total_inputs, known_edible_g=ds(value.known_edible_g),
                                         total_edible_g=ds(value.total_edible_g), complete=value.complete) for metric, value in batch.coverage.items()},
        retention_reviewed=dict(batch.retention_reviewed))


def component_view(db, row):
    component = db.get(m.Component, row.component_id)
    inputs = db.scalars(select(m.ComponentInput).where(m.ComponentInput.household_id == row.household_id,
                                                     m.ComponentInput.component_version_id == row.id).order_by(m.ComponentInput.id)).all()
    lines = []
    for line in inputs:
        ingredient = db.get(Ingredient, line.ingredient_id) if line.ingredient_id else None
        lines.append(ComponentInputView(id=line.id, ingredient_id=line.ingredient_id,
                     ingredient_name=ingredient.canonical_name if ingredient else None, state=ingredient.state if ingredient else None,
                     raw_line=line.raw_line, purchase_qty=ds(line.purchase_qty), edible_qty=ds(line.edible_qty),
                     profile_id=line.profile_id, edible_g=ds(line.edible_g), unit=line.unit, confirmed=line.confirmed))
    return ComponentView(id=row.id, revision=row.revision, component_id=row.component_id, name=component.name, output_quantity=ds(row.output_quantity), unit=row.unit,
                         preparation_variant=row.preparation_variant, allergens=row.allergens, reuse_confirmed=row.reuse_confirmed,
                         storage_notes=row.storage_notes, nutrient_retention=dict(row.nutrient_retention or {}),
                         nutrition=component_nutrition_view(db, row), inputs=lines)


def list_components(db, household_id):
    rows = db.scalars(select(m.ComponentVersion).where(m.ComponentVersion.household_id == household_id).order_by(m.ComponentVersion.updated_at.desc(), m.ComponentVersion.id)).all()
    return [component_view(db, row) for row in rows]


def create_component(db, household_id, body, now):
    if body.component_id:
        component = scoped(db, m.Component, household_id, body.component_id)
        if component.name != body.name:
            fail(422, 'COMPONENT_NAME_CONFLICT', 'A new version retains its component name.')
    else:
        component = m.Component(household_id=household_id, name=body.name, updated_at=now)
        db.add(component)
        db.flush()
    row = m.ComponentVersion(household_id=household_id, component_id=component.id, output_quantity=Decimal(body.output_quantity),
                            unit=body.unit, preparation_variant=body.preparation_variant, allergens=body.allergens,
                            reuse_confirmed=body.reuse_confirmed, storage_notes=body.storage_notes,
                            nutrient_retention=dict(body.nutrient_retention), updated_at=now)
    db.add(row)
    db.flush()
    for line in body.inputs:
        if line.ingredient_id:
            ingredient = scoped(db, Ingredient, household_id, line.ingredient_id)
            if line.confirmed and ingredient.state == 'unknown':
                fail(422, 'INGREDIENT_STATE_CONFLICT', 'Resolve the ingredient state before confirming inputs.')
        if line.profile_id:
            profile = scoped(db, NutrientProfile, household_id, line.profile_id)
            if profile.ingredient_id != line.ingredient_id:
                fail(422, 'PROFILE_INGREDIENT_MISMATCH', 'Pin a nutrient profile that belongs to the same ingredient.')
        db.add(m.ComponentInput(household_id=household_id, component_version_id=row.id, ingredient_id=line.ingredient_id,
               raw_line=line.raw_line, purchase_qty=Decimal(line.purchase_qty) if line.purchase_qty is not None else None,
               edible_qty=Decimal(line.edible_qty) if line.edible_qty is not None else None,
               profile_id=line.profile_id, edible_g=Decimal(line.edible_g) if line.edible_g is not None else None,
               unit=line.unit, confirmed=line.confirmed, updated_at=now))
    db.flush()
    return component_view(db, row)


def recipe_purchases(db, household_id, recipe_id):
    record = recipe(db, household_id, recipe_id)
    version = db.get(RecipeVersion, record.current_version_id)
    lines = db.scalars(select(RecipeIngredient).where(RecipeIngredient.household_id == household_id,
                      RecipeIngredient.recipe_version_id == version.id).order_by(RecipeIngredient.position)).all()
    components = {row.source_line_id: row for row in db.scalars(select(m.RecipeComponent).where(m.RecipeComponent.household_id == household_id,
                                                                m.RecipeComponent.recipe_version_id == version.id))}
    views = []
    for line in lines:
        component = components.get(line.id)
        version_component = db.get(m.ComponentVersion, component.component_version_id) if component else None
        name = db.get(m.Component, version_component.component_id).name if version_component else None
        ingredient = db.get(Ingredient, line.ingredient_id) if line.ingredient_id else None
        views.append(PurchaseLineView(id=line.id, revision=line.revision, raw_line=line.raw_line,
                     ingredient_id=None if component else line.ingredient_id, ingredient_name=ingredient.canonical_name if ingredient and not component else None,
                     state=ingredient.state if ingredient and not component else None,
                     component_version_id=component.component_version_id if component else None, component_name=name,
                     quantity=ds(component.output_quantity if component else line.purchase_qty), unit=component.unit if component else line.purchase_unit,
                     confirmed=component.confirmed if component else line.purchase_confirmed))
    return RecipePurchaseView(recipe_id=record.id, recipe_version_id=version.id, revision=record.revision,
                              servings=ds(effective_base(db, version)), lines=views)


def map_purchase(db, household_id, line_id, body, now):
    line = scoped(db, RecipeIngredient, household_id, line_id)
    revision(line, body.expected_revision)
    version = db.get(RecipeVersion, line.recipe_version_id)
    record = recipe(db, household_id, version.recipe_id)
    if record.current_version_id != version.id:
        fail(409, 'SOURCE_VERSION_CHANGED', 'Reload the current source version before correcting purchases.')
    component = db.scalar(select(m.RecipeComponent).where(m.RecipeComponent.household_id == household_id, m.RecipeComponent.source_line_id == line.id))
    if body.component_version_id:
        source = scoped(db, m.ComponentVersion, household_id, body.component_version_id)
        if convert(Quantity(Decimal(body.quantity), body.unit), source.unit) is None:
            fail(422, 'COMPONENT_UNIT_CONFLICT', 'Use a quantity compatible with the component output.')
        fields = dict(component_version_id=source.id, output_quantity=Decimal(body.quantity), unit=body.unit, confirmed=body.confirmed)
        if component is None:
            component = m.RecipeComponent(household_id=household_id, recipe_version_id=version.id, source_line_id=line.id, updated_at=now, **fields)
            db.add(component)
        else:
            for field, value in fields.items():
                setattr(component, field, value)
            touch(component, now)
        line.purchase_confirmed, line.mapping_origin = False, None
        line.confirmed = False
    else:
        ingredient = scoped(db, Ingredient, household_id, body.ingredient_id) if body.ingredient_id else None
        if ingredient and body.confirmed and ingredient.state == 'unknown':
            fail(422, 'INGREDIENT_STATE_CONFLICT', 'Resolve the ingredient state before confirming purchases.')
        if component:
            db.delete(component)
        if line.ingredient_id != body.ingredient_id:
            # A different canonical ingredient invalidates the old nutrient mapping.
            line.profile_id, line.confirmed = None, False
        line.ingredient_id = body.ingredient_id
        line.purchase_qty = Decimal(body.quantity) if body.quantity is not None else None
        line.purchase_unit, line.purchase_confirmed, line.mapping_origin = body.unit, body.confirmed, None
    touch(line, now)
    touch(record, now)
    db.flush()
    return recipe_purchases(db, household_id, record.id)


def lot_label(db, row):
    if row.ingredient_id:
        return db.get(Ingredient, row.ingredient_id).canonical_name
    return db.get(m.Component, db.get(m.ComponentVersion, row.component_version_id).component_id).name


@decimal_context
def lot_view(db, row):
    allocations = db.scalars(select(m.Allocation).where(m.Allocation.household_id == row.household_id,
                            m.Allocation.lot_id == row.id, m.Allocation.active.is_(True)).order_by(m.Allocation.id)).all()
    reserved = sum((allocation.quantity for allocation in allocations), Decimal(0))
    reservations = []
    for allocation in allocations:
        production = db.get(Production, allocation.production_id)
        title = db.get(RecipeVersion, production.recipe_version_id).title if production.recipe_version_id else production.manual_title
        reservations.append(ReservationView(id=allocation.id, revision=allocation.revision, production_id=allocation.production_id,
                            production_title=title, quantity=ds(allocation.quantity), manual=allocation.manual))
    fields = {field: getattr(row, field) for field in LotView.model_fields if hasattr(row, field)}
    fields['quantity'] = ds(row.quantity)
    return LotView(**fields, label=lot_label(db, row), reserved_qty=ds(reserved), reservation_unit=row.unit, reservations=reservations)


def list_lots(db, household_id):
    return [lot_view(db, row) for row in db.scalars(select(m.Lot).where(m.Lot.household_id == household_id).order_by(m.Lot.updated_at.desc(), m.Lot.id))]


@decimal_context
def save_lot(db, household_id, body, now, id=None):
    if body.ingredient_id:
        scoped(db, Ingredient, household_id, body.ingredient_id)
    else:
        component = scoped(db, m.ComponentVersion, household_id, body.component_version_id)
        if convert(Quantity(Decimal(body.quantity), body.unit), component.unit) is None:
            fail(422, 'COMPONENT_UNIT_CONFLICT', 'Use stock units compatible with the component output.')
        if body.prepared_at and body.available_at < body.prepared_at:
            fail(422, 'INVALID_STOCK_HISTORY', 'A prepared component cannot be available before preparation.', field='available_at')
    fields = body.model_dump(exclude={'expected_revision'})
    fields['quantity'] = Decimal(body.quantity)
    if id:
        row = scoped(db, m.Lot, household_id, id)
        revision(row, body.expected_revision)
        from app.modules.planner.placements import canonical_lot_batch
        untracked = canonical_lot_batch(db,household_id,row.id) is None
        occupancy_increased = fields['quantity'] > row.quantity or (row.status not in ('available','quarantined') and fields['status'] in ('available','quarantined'))
        occupancy_moved = any(fields[field] != getattr(row,field) for field in ('location','cooled_at','frozen_at','thawed_at'))
        budget_review = untracked and fields['quantity'] > 0 and fields['status'] in ('available','quarantined') and (occupancy_increased or occupancy_moved)
        if row.provenance.get('cooking_batch_id'):
            for field in ('opened_at','cooled_at','frozen_at','thawed_at'):
                if getattr(row,field) is not None and fields[field] != getattr(row,field):
                    fail(409,'LOT_PROVENANCE_IMMUTABLE','Retain the actual recorded component lifecycle transitions.')
            if fields['available_at'] < row.available_at:
                fail(409,'LOT_PROVENANCE_IMMUTABLE','Retain original component availability.')
            for field in ('available_at','prepared_at','opened_at','cooled_at','frozen_at','thawed_at'):
                if fields[field] is not None and fields[field] > now:
                    fail(422,'ACTUAL_TIME_IN_FUTURE','Record completed actual component transitions.')
            if fields['provenance'].get('cooking_batch_id') != row.provenance['cooking_batch_id'] or fields['prepared_at'] != row.prepared_at:
                fail(409,'LOT_PROVENANCE_IMMUTABLE','Retain the original actual batch and preparation history.')
            if row.use_by is not None and (fields['use_by'] is None or fields['use_by'] > row.use_by):
                fail(409,'ACTUAL_SAFETY_CONFLICT','The original actual output deadline cannot be extended.')
        if any(getattr(row, field) != fields[field] for field in ('ingredient_id', 'component_version_id', 'unit')):
            fail(409, 'LOT_IDENTITY_IMMUTABLE', 'Record another lot instead of changing its historical identity or unit.')
        if body.shopping_item_id != row.shopping_item_id:
            fail(409, 'LOT_PURCHASE_SOURCE_IMMUTABLE', 'A purchase transfer can only be recorded on a new lot.')
        if row.shopping_item_id and row.quantity != fields['quantity']:
            fail(409, 'LOT_PURCHASE_SOURCE_IMMUTABLE', 'A transferred quantity retains its original purchase credit.')
        allocations = db.scalars(select(m.Allocation).where(m.Allocation.household_id == household_id, m.Allocation.lot_id == row.id, m.Allocation.active.is_(True))).all()
        fixed = sum((allocation.quantity for allocation in allocations if allocation.manual), Decimal(0))
        if fields['quantity'] < fixed:
            fail(409, 'LOT_RESERVED', 'Release fixed reservations before reducing stock below their assigned quantity.')
        # A physical recount/storage change invalidates generated reservations.
        # Fixed reservations remain held and require explicit review if invalid.
        for allocation in allocations:
            if not allocation.manual:
                allocation.active = False
                touch(allocation, now)
        db.flush()
        for field, value in fields.items():
            setattr(row, field, value)
        touch(row, now)
    else:
        if body.shopping_item_id:
            from app.modules.shopping.models import ShoppingItem
            item = scoped(db, ShoppingItem, household_id, body.shopping_item_id)
            if not body.ingredient_id or item.ingredient_id != body.ingredient_id:
                fail(422, 'LOT_PURCHASE_IDENTITY_CONFLICT', 'Stock must retain the purchased ingredient identity.')
            conversion_row = get_conversion(db, household_id, body.ingredient_id)
            conversion = Conversion(Quantity(conversion_row.source_qty, conversion_row.source_unit), Quantity(conversion_row.target_qty, conversion_row.target_unit), conversion_row.confirmed) if conversion_row else None
            transferred = convert(Quantity(Decimal(body.quantity), body.unit), item.unit, conversion)
            if transferred is None:
                fail(422, 'LOT_UNIT_UNRESOLVED', 'Confirm the conversion before transferring a purchase to stock.')
            if transferred.value > item.purchased_qty:
                fail(409, 'PURCHASE_CREDIT_INSUFFICIENT', 'The lot exceeds the recorded purchase quantity.')
            # Move the credit instead of counting the same purchase and physical
            # lot twice. Later recalculation deducts the new lot normally.
            item.purchased_qty -= transferred.value
            item.checked = item.purchased_qty >= item.required_qty
            touch(item, now)
        row = m.Lot(household_id=household_id, updated_at=now, transferred_quantity=fields['quantity'] if body.shopping_item_id else None, **fields)
        db.add(row)
        budget_review = fields['quantity'] > 0 and fields['status'] in ('available','quarantined')
    if budget_review:
        invalidate_untracked_capacity(db,household_id,now)
    db.flush()
    return lot_view(db, row)


@decimal_context
def reserve_lot(db, household, lot_id, body, now):
    from dataclasses import replace
    from app.modules.shopping import engine
    from . import allocation as stock
    row = scoped(db, m.Lot, household.id, lot_id)
    revision(row, body.expected_revision)
    scoped(db, Production, household.id, body.production_id)
    allocations = db.scalars(select(m.Allocation).where(m.Allocation.household_id == household.id)).all()
    # This request replaces this lot/production's fixed amount. Generated choices
    # are recalculated afterwards; other people's explicit reservations stay held.
    for allocation in allocations:
        if allocation.active and (not allocation.manual or (allocation.lot_id == lot_id and allocation.production_id == body.production_id)):
            allocation.active = False
            touch(allocation, now)
    db.flush()
    calculated = engine.calculate(db, household)
    fixed = {(str(allocation.lot_id), allocation.need_key): allocation for allocation in allocations if allocation.active and allocation.manual}
    held = sum((allocation.quantity for allocation in fixed.values() if allocation.lot_id == lot_id), Decimal(0))
    if Decimal(body.quantity) > row.quantity-held:
        fail(409, 'STOCK_OVERALLOCATED', 'The requested amount exceeds unreserved stock.')
    stock_lot = next(lot for lot in engine.lots_for(db, household.id) if lot.id == str(lot_id))
    target = []
    for need in calculated.needs:
        if need.production_id != str(body.production_id) or need.key != stock_lot.key:
            continue
        reserved = sum((assignment.assigned.value for assignment in calculated.allocations
                        if assignment.need_id == need.id and (assignment.lot_id, assignment.need_id) in fixed), Decimal(0))
        target.append(replace(need, quantity=Quantity(max(Decimal(0), need.quantity.value-reserved), need.quantity.unit)))
    if not target:
        fail(409, 'RESERVATION_DEMAND_CHANGED', 'This production has no matching confirmed stock demand.')
    result = stock.allocate(target, [replace(stock_lot, quantity=Quantity(Decimal(body.quantity), row.unit))], conversions=engine.conversions_for(db, household.id))
    assigned = sum((allocation.lot_quantity.value for allocation in result.allocations), Decimal(0))
    if assigned != Decimal(body.quantity):
        code = 'RESERVATION_INVALID' if any(result.rejected.values()) else 'RESERVATION_EXCEEDS_DEMAND'
        fail(409, code, 'Review stock eligibility and the production demand before reserving this amount.')
    existing = {(allocation.lot_id, allocation.need_key): allocation for allocation in allocations}
    for assignment in result.allocations:
        allocation = existing.get((lot_id, assignment.need_id))
        if allocation is None:
            allocation = m.Allocation(household_id=household.id, lot_id=lot_id, production_id=body.production_id,
                                     need_key=assignment.need_id, quantity=assignment.lot_quantity.value, manual=True, active=True, updated_at=now)
            db.add(allocation)
        else:
            allocation.quantity, allocation.manual, allocation.active = assignment.lot_quantity.value, True, True
            touch(allocation, now)
    touch(row, now)
    db.flush()
    return lot_view(db, row)


def release_reservation(db, household_id, lot_id, allocation_id, expected_revision, now):
    lot = scoped(db, m.Lot, household_id, lot_id)
    allocation = scoped(db, m.Allocation, household_id, allocation_id)
    if allocation.lot_id != lot_id:
        fail(404, 'NOT_FOUND', 'The lot reservation was not found.')
    revision(allocation, expected_revision)
    if not allocation.manual:
        fail(409, 'RESERVATION_GENERATED', 'Generated reservations follow recalculated shopping demand.')
    allocation.active = False
    touch(allocation, now)
    touch(lot, now)


def invalidate_untracked_capacity(db,household_id,now):
    # Text locations do not identify which quantitative budget changed. Preserve
    # all values conservatively until the household reviews free untracked space.
    from app.modules.planner.cooking_models import KitchenStorage
    for row in db.scalars(select(KitchenStorage).where(KitchenStorage.household_id == household_id,KitchenStorage.confirmed.is_(True))):
        row.confirmed = False
        touch(row,now)

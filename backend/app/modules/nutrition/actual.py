"""Nutrition of an actual cooking batch: recorded physical inputs over the real output.

Planned lines supply only their explicitly pinned profile and edible mass; the
recorded lot quantity scales that mass against the planned purchase quantity.
A planned input without a recorded lot, an unplanned ingredient lot, a missing
conversion or a missing pin keeps the affected metrics unknown. Nominal yield
never replaces the recorded output, and zero output has no per-unit density.
"""
from dataclasses import dataclass, field
from decimal import Decimal, localcontext
from typing import Mapping
from uuid import UUID

from app.modules.nutrition.calculations import METRICS, Coverage, Input, NutritionConflict, Profile, calculate
from app.modules.nutrition.components import ComponentBatch, component_use, reviewed_retention


@dataclass(frozen=True)
class PlannedIngredient:
    id: str
    key: str
    label: str
    edible_g: Decimal | None
    profile: Profile | None
    confirmed: bool
    purchase: Decimal | None  # planned purchase quantity in the key's reference unit


@dataclass(frozen=True)
class RecordedComponent:
    id: str
    key: str
    quantity: Decimal | None  # recorded use in the component's own output unit
    batch: ComponentBatch | None


@dataclass(frozen=True)
class ActualResult:
    totals: Mapping[str, Decimal | None]
    known_totals: Mapping[str, Decimal]
    per_unit: Mapping[str, Decimal | None]
    coverage: Mapping[str, Coverage]
    retention_reviewed: Mapping[str, bool]
    unrecorded: tuple[str, ...] = field(default=())
    unplanned: tuple[str, ...] = field(default=())


def actual_nutrition(planned: list[PlannedIngredient], planned_components: Mapping[str, str], used: Mapping[str, Decimal | None],
                     components: list[RecordedComponent], actual_quantity: Decimal,
                     retention: Mapping[str, Decimal | None]) -> ActualResult:
    """``used`` maps ingredient keys to recorded quantity in the planned reference unit (None: not convertible)."""
    if not isinstance(actual_quantity, Decimal) or not actual_quantity.is_finite() or actual_quantity < 0:
        raise NutritionConflict('INVALID_SERVINGS')
    if set(retention) - set(METRICS):
        raise NutritionConflict('INVALID_NUTRIENT')
    factors = {metric: reviewed_retention(retention.get(metric)) for metric in METRICS}
    inputs, unrecorded, unplanned = [], [], []
    totals_purchase: dict[str, Decimal | None] = {}
    for item in planned:
        current = totals_purchase.setdefault(item.key, Decimal(0))
        totals_purchase[item.key] = None if current is None or item.purchase is None else current + item.purchase
    for item in planned:
        quantity, total = used.get(item.key), totals_purchase[item.key]
        if item.confirmed and item.edible_g == 0:
            inputs.append(Input(item.id, Decimal(0), item.profile, True))
            continue
        if item.key not in used:
            unrecorded.append(item.label)
        with localcontext() as context:
            context.prec = 40
            scaled = item.edible_g * quantity / total if None not in (item.edible_g, quantity, total) and total > 0 else None
        inputs.append(Input(item.id, scaled, item.profile, item.confirmed and scaled is not None))
    planned_keys = {item.key for item in planned}
    for key in sorted(set(used) - planned_keys - set(planned_components)):
        unplanned.append(key)
        inputs.append(Input('u:' + key, None, None, False))
    seen = set()
    for item in components:
        seen.add(item.key)
        if item.key not in planned_components:
            unplanned.append(item.key)
        inputs.append(component_use('c:' + item.id, item.quantity, item.batch, True))
    for key, label in sorted(planned_components.items()):
        if key not in seen:
            unrecorded.append(label)
            inputs.append(Input('c:' + key, None, None, False))
    raw = calculate(inputs, Decimal(1))
    totals, known, per_unit, coverage, reviewed = {}, {}, {}, {}, {}
    with localcontext() as context:
        context.prec = 40
        for metric in METRICS:
            factor = factors[metric]
            original = raw[metric]
            reviewed[metric] = factor is not None
            known[metric] = original.known_value * (factor if factor is not None else Decimal(1))
            totals[metric] = original.value * factor if original.value is not None and factor is not None else None
            per_unit[metric] = totals[metric] / actual_quantity if totals[metric] is not None and actual_quantity > 0 else None
            coverage[metric] = Coverage(original.coverage.known_inputs, original.coverage.total_inputs, original.coverage.known_edible_g,
                                        original.coverage.total_edible_g, original.coverage.complete and factor is not None)
    return ActualResult(totals, known, per_unit, coverage, reviewed, tuple(unrecorded), tuple(unplanned))


def batch_nutrition(db, batch, depth=0):
    """Load the pinned planned inputs and the immutable recorded lots of one cooking batch."""
    import hashlib
    import json
    from sqlalchemy import select
    from app.modules.inventory import models as inv
    from app.modules.inventory.quantities import Conversion, Quantity, convert
    from app.modules.nutrition.components import ComponentBatch, load_batch
    from app.modules.nutrition.models import NutrientProfile, RecipeIngredient
    from app.modules.plans.models import Production
    from app.modules.planner.actual_models import CookingBatch
    from app.modules.recipes.nutrition import decimal_string

    household_id = batch.household_id
    snapshot = batch.input_snapshot or []

    def conversion(ingredient_id):
        row = db.scalar(select(inv.IngredientConversion).where(inv.IngredientConversion.household_id == household_id,
                                                               inv.IngredientConversion.ingredient_id == ingredient_id))
        return Conversion(Quantity(row.source_qty, row.source_unit), Quantity(row.target_qty, row.target_unit), row.confirmed) if row else None

    rows, planned_components, retention, marks = [], {}, {m: Decimal(1) for m in METRICS}, []
    if batch.production_id:
        production = db.get(Production, batch.production_id)
        if production.recipe_version_id:
            lines = db.scalars(select(RecipeIngredient).where(RecipeIngredient.household_id == household_id,
                               RecipeIngredient.recipe_version_id == production.recipe_version_id).order_by(RecipeIngredient.position)).all()
            uses = {use.source_line_id: use for use in db.scalars(select(inv.RecipeComponent).where(
                inv.RecipeComponent.household_id == household_id, inv.RecipeComponent.recipe_version_id == production.recipe_version_id))}
            for line in lines:
                use = uses.get(line.id)
                if use is not None:
                    planned_components['k:' + str(use.component_version_id)] = line.raw_line
                    continue
                rows.append((str(line.id), line.ingredient_id, line.raw_line, line.edible_g, line.profile_id,
                             line.confirmed, line.purchase_qty if line.purchase_confirmed else None, line.purchase_unit, line.revision))
    else:
        version = db.get(inv.ComponentVersion, batch.component_version_id)
        retention = {metric: Decimal(value) for metric, value in (version.nutrient_retention or {}).items()}
        for row in db.scalars(select(inv.ComponentInput).where(inv.ComponentInput.household_id == household_id,
                              inv.ComponentInput.component_version_id == version.id).order_by(inv.ComponentInput.id)):
            rows.append((str(row.id), row.ingredient_id, row.raw_line, row.edible_g, row.profile_id, row.confirmed,
                         row.purchase_qty if row.confirmed else None, row.unit, row.revision))
    profiles = {p.id: p for p in db.scalars(select(NutrientProfile).where(NutrientProfile.household_id == household_id,
                NutrientProfile.id.in_([row[4] for row in rows if row[4]])))}
    # Recorded ingredient lots grouped by identity, in the first recorded lot's unit.
    lots, reference = {}, {}
    for entry in snapshot:
        if entry.get('ingredient_id'):
            key = 'i:' + entry['ingredient_id']
            lots.setdefault(key, []).append(entry)
            reference.setdefault(key, entry['unit'])
    used = {}
    for key, entries in lots.items():
        ingredient_id = entries[0]['ingredient_id']
        converted = [convert(Quantity(Decimal(entry['quantity_used']), entry['unit']), reference[key], conversion(ingredient_id)) for entry in entries]
        used[key] = None if any(value is None for value in converted) else sum((value.value for value in converted), Decimal(0))
    planned = []
    for ident, ingredient_id, label, edible, profile_id, confirmed, purchase, unit, revision in rows:
        key = 'i:' + str(ingredient_id) if ingredient_id else 'l:' + ident
        profile = profiles.get(profile_id)
        pin = Profile({m: getattr(profile, m) for m in METRICS}, profile.basis_g, profile.source, profile.source_version) if profile else None
        quantity = None
        if purchase is not None and key in reference and unit:
            moved = convert(Quantity(purchase, unit), reference[key], conversion(ingredient_id))
            quantity = moved.value if moved else None
        elif purchase is not None and key not in reference:
            quantity = purchase
        planned.append(PlannedIngredient('p:' + ident, key, label, edible, pin, bool(confirmed and (edible == 0 or profile is not None and profile.confirmed)), quantity))
        marks.append((ident, revision, str(profile_id), str(profile.revision) if profile else None, decimal_string(edible)))
    recorded = []
    for index, entry in enumerate(snapshot):
        if not entry.get('component_version_id'):
            continue
        version = db.get(inv.ComponentVersion, UUID(entry['component_version_id']))
        quantity = Decimal(entry['quantity_used'])
        source_id = db.scalar(select(inv.Lot.provenance).where(inv.Lot.household_id == household_id, inv.Lot.id == UUID(entry['lot_id'])))
        earlier = db.get(CookingBatch, UUID(source_id['cooking_batch_id'])) if source_id and source_id.get('cooking_batch_id') and depth < 10 else None
        if earlier is not None and earlier.household_id == household_id and earlier.actual_quantity > 0:
            # A lot made by an actual batch uses that batch's recorded density, not the nominal recipe.
            result = batch_nutrition(db, earlier, depth + 1)
            moved = convert(Quantity(quantity, entry['unit']), earlier.unit)
            source = ComponentBatch(earlier.actual_quantity, result['result'].totals, result['result'].known_totals, result['result'].coverage,
                                    result['result'].retention_reviewed)
            marks.append(('lot', entry['lot_id'], result['fingerprint']))
        else:
            source, print_, _ = load_batch(db, version)
            moved = convert(Quantity(quantity, entry['unit']), version.unit)
            marks.append(('lot', entry['lot_id'], print_))
        recorded.append(RecordedComponent(str(index), 'k:' + entry['component_version_id'], moved.value if moved else None, source if moved else None))
    result = actual_nutrition(planned, planned_components, used, recorded, batch.actual_quantity, retention)
    fingerprint = hashlib.sha256(json.dumps({'batch': str(batch.id), 'quantity': decimal_string(batch.actual_quantity), 'unit': batch.unit,
        'inputs': snapshot, 'planned': marks, 'retention': {k: decimal_string(v) for k, v in sorted(retention.items())}},
        sort_keys=True, default=str).encode()).hexdigest()
    return {'result': result, 'fingerprint': fingerprint}


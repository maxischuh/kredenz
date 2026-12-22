"""Component batch nutrition: pinned profiles/edible masses, reviewed retention, counted once.

A recipe line explicitly replaced by a component use contributes through the
component's batch totals only; its own ingredient mapping is never added again.
Purchase quantities never enter this module. Retention is an explicit reviewed
factor per metric; an unreviewed metric stays unknown instead of being assumed.
"""
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Mapping

from app.modules.nutrition.calculations import METRICS, Coverage, Input, NutritionConflict, Profile, calculate

MAX_RETENTION = Decimal(10)


@dataclass(frozen=True)
class ComponentBatch:
    """Absolute nutrient totals for one complete nominal batch of ``output_quantity`` units."""
    output_quantity: Decimal
    totals: Mapping[str, Decimal | None]
    known_totals: Mapping[str, Decimal]
    coverage: Mapping[str, Coverage]
    retention_reviewed: Mapping[str, bool]

    def per_unit(self, metric: str) -> Decimal | None:
        value = self.totals[metric]
        with localcontext() as context:
            context.prec = 40
            return None if value is None else value / self.output_quantity


def reviewed_retention(value: Decimal | None) -> Decimal | None:
    if value is None:
        return None
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0 or value > MAX_RETENTION:
        raise NutritionConflict('INVALID_RETENTION')
    return value


def component_batch(inputs, retention: Mapping[str, Decimal | None], output_quantity: Decimal) -> ComponentBatch:
    if not isinstance(output_quantity, Decimal) or not output_quantity.is_finite() or output_quantity <= 0:
        raise NutritionConflict('INVALID_SERVINGS')
    if set(retention) - set(METRICS):
        raise NutritionConflict('INVALID_NUTRIENT')
    factors = {metric: reviewed_retention(retention.get(metric)) for metric in METRICS}
    raw = calculate(inputs, Decimal(1))
    totals, known, coverage, reviewed = {}, {}, {}, {}
    with localcontext() as context:
        context.prec = 40
        for metric in METRICS:
            factor = factors[metric]
            reviewed[metric] = factor is not None
            known[metric] = raw[metric].known_value * (factor if factor is not None else Decimal(1))
            totals[metric] = raw[metric].value * factor if raw[metric].value is not None and factor is not None else None
            original = raw[metric].coverage
            coverage[metric] = Coverage(original.known_inputs, original.total_inputs, original.known_edible_g,
                                        original.total_edible_g, original.complete and factor is not None)
    return ComponentBatch(output_quantity, totals, known, coverage, reviewed)


def component_use(id: str, quantity: Decimal | None, batch: ComponentBatch | None, confirmed: bool) -> Input:
    """Represent one explicit recipe use as a single input whose basis is the nominal batch.

    ``quantity`` is expressed in the component's own output unit. A use whose
    quantity, batch or confirmation is unavailable remains an unknown input.
    """
    if batch is None or quantity is None:
        return Input(id, quantity, None, False)
    return Input(id, quantity, Profile(dict(batch.totals), batch.output_quantity, 'component', 'batch'), confirmed)


def load_batch(db, version):
    """Load a pinned component batch; returns ``(batch, fingerprint, input_rows)``.

    Only explicitly pinned, confirmed profiles and edible masses count. No
    profile is ever taken from an ingredient's current default.
    """
    import hashlib
    import json
    from sqlalchemy import select
    from app.modules.inventory.models import ComponentInput
    from app.modules.nutrition.models import NutrientProfile
    from app.modules.recipes.nutrition import decimal_string

    rows = db.scalars(select(ComponentInput).where(ComponentInput.household_id == version.household_id,
                                                   ComponentInput.component_version_id == version.id).order_by(ComponentInput.id)).all()
    profiles = {row.id: row for row in db.scalars(select(NutrientProfile).where(
        NutrientProfile.household_id == version.household_id, NutrientProfile.id.in_([row.profile_id for row in rows if row.profile_id])))}
    inputs = []
    for row in rows:
        profile = profiles.get(row.profile_id)
        values = {metric: getattr(profile, metric) for metric in METRICS} if profile else None
        inputs.append(Input(str(row.id), row.edible_g, Profile(values, profile.basis_g, profile.source, profile.source_version) if profile else None,
                            row.confirmed and profile is not None and profile.confirmed))
    retention = {metric: Decimal(value) for metric, value in (version.nutrient_retention or {}).items()}
    batch = component_batch(inputs, retention, version.output_quantity)
    fingerprint = hashlib.sha256(json.dumps({
        'version': str(version.id), 'output': decimal_string(version.output_quantity),
        'retention': {metric: decimal_string(value) for metric, value in sorted(retention.items())},
        'inputs': [(str(row.id), row.revision, str(row.profile_id), decimal_string(row.edible_g), row.confirmed) for row in rows],
        'profiles': [(str(profile.id), profile.revision, profile.source_version) for profile in sorted(profiles.values(), key=lambda value: value.id)],
    }, sort_keys=True).encode()).hexdigest()
    return batch, fingerprint, rows

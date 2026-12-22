"""Pure component expansion, purchasing and route grouping.

Callers supply approved production demand once, not weekly snapshot totals.
Explicit component batch identities decide reuse; no text similarity is inferred.
"""
from dataclasses import dataclass, replace
from decimal import Decimal, ROUND_CEILING, localcontext
from typing import Iterable, Mapping

from app.modules.inventory.allocation import AllocationResult, Lot, Need, Reservation, StockKey, allocate
from app.modules.inventory.quantities import Conversion, InventoryConflict, Quantity, convert, decimal_context, nonnegative, scaled_shares

DEFAULT_SECTIONS = ('produce', 'bakery', 'dry_goods', 'canned_goods', 'refrigerated', 'meat_fish', 'miscellaneous', 'frozen')


@dataclass(frozen=True)
class ComponentInput:
    id: str
    key: StockKey | None
    purchase: Quantity | None
    confirmed: bool
    raw_line: str

    def __post_init__(self):
        if not self.id or (self.key is not None and self.key.kind != 'ingredient'):
            raise InventoryConflict('INVALID_COMPONENT_INPUT')


@dataclass(frozen=True)
class ComponentBatch:
    id: str
    version_id: str
    preparation_variant: str
    output: Quantity
    needs: tuple[Need, ...]
    inputs: tuple[ComponentInput, ...]
    reuse_confirmed: bool

    def __post_init__(self):
        nonnegative(self.output.value, positive=True)
        if not self.id or not self.version_id or not self.preparation_variant:
            raise InventoryConflict('INVALID_COMPONENT')
        if len({line.id for line in self.inputs}) != len(self.inputs):
            raise InventoryConflict('DUPLICATE_COMPONENT_INPUT')
        for need in self.needs:
            if need.key != StockKey('component', self.version_id, self.preparation_variant):
                raise InventoryConflict('COMPONENT_VERSION_CONFLICT')
            if convert(need.quantity, self.output.unit) is None:
                raise InventoryConflict('COMPONENT_UNIT_CONFLICT')
        if len(self.needs) > 1 and not self.reuse_confirmed:
            raise InventoryConflict('COMPONENT_REUSE_UNCONFIRMED')


@dataclass(frozen=True)
class Unresolved:
    code: str
    production_id: str
    source_id: str
    raw_line: str


@dataclass(frozen=True)
class Expansion:
    ingredients: tuple[Need, ...]
    allocations: AllocationResult
    residual_batches: Mapping[str, Quantity]
    unresolved: tuple[Unresolved, ...]


def expand_components(batches: Iterable[ComponentBatch], lots: Iterable[Lot],
                      reservations: Iterable[Reservation] = ()) -> Expansion:
    batches = tuple(batches)
    if len({batch.id for batch in batches}) != len(batches):
        raise InventoryConflict('DUPLICATE_COMPONENT_BATCH')
    allocation = allocate((need for batch in batches for need in batch.needs), lots, reservations)
    ingredients, unresolved, residual = [], [], {}
    with localcontext() as context:
        context.prec = 40
        for batch in batches:
            total = Decimal(0)
            uncovered = [need for need in batch.needs if allocation.remaining[need.id].value > 0]
            first = min((need.needed_at for need in uncovered), default=None)
            last = max((need.consumption_end for need in uncovered), default=None)
            outputs = tuple(convert(allocation.remaining[need.id], batch.output.unit).value for need in batch.needs)
            shares = {line.id: scaled_shares(line.purchase.value, outputs, batch.output.value)
                      for line in batch.inputs if line.confirmed and line.key is not None and line.purchase is not None}
            for index, need in enumerate(batch.needs):
                output = Quantity(outputs[index], batch.output.unit)
                total += output.value
                if output.value == 0:
                    continue
                for line in batch.inputs:
                    if not line.confirmed or line.key is None or line.purchase is None:
                        unresolved.append(Unresolved('COMPONENT_INPUT_UNRESOLVED', need.production_id, line.id, line.raw_line))
                        continue
                    if line.purchase.value == 0:
                        continue
                    ingredients.append(replace(need, id=f'component:{batch.id}:{need.id}:{line.id}', key=line.key,
                                               quantity=Quantity(shares[line.id][index], line.purchase.unit),
                                               needed_at=first, consumption_end=last))
            residual[batch.id] = Quantity(total, batch.output.unit)
    return Expansion(tuple(ingredients), allocation, residual, tuple(unresolved))


@dataclass(frozen=True)
class Purchase:
    net: Quantity
    purchase: Quantity
    leftover: Quantity
    packages: int | None


def round_purchase(net: Quantity, package: Quantity | None = None,
                   conversion: Conversion | None = None) -> Purchase:
    normalized = net.normalized()
    if package is None:
        return Purchase(normalized, normalized, Quantity(Decimal(0), normalized.unit), None)
    nonnegative(package.value, positive=True)
    pack = convert(package, normalized.unit, conversion)
    if pack is None:
        raise InventoryConflict('PACKAGE_UNIT_UNRESOLVED')
    with localcontext() as context:
        context.prec = 40
        count = int((normalized.value / pack.value).to_integral_value(rounding=ROUND_CEILING))
        purchased = pack.value * count
        return Purchase(normalized, Quantity(purchased, normalized.unit), Quantity(purchased-normalized.value, normalized.unit), count)


@dataclass(frozen=True)
class Group:
    key: StockKey
    required: Quantity
    production_ids: tuple[str, ...]
    recipe_ids: tuple[str, ...]
    need_ids: tuple[str, ...]


def group_needs(needs: Iterable[Need], conversions: Mapping[StockKey, Conversion] | None = None) -> tuple[Group, ...]:
    groups = {}
    seen = set()
    with localcontext() as context:
        context.prec = 40
        for need in needs:
            if need.id in seen:
                raise InventoryConflict('DUPLICATE_STOCK_INPUT')
            seen.add(need.id)
            quantity = need.quantity.normalized()
            conversion = (conversions or {}).get(need.key)
            if conversion is not None and conversion.confirmed:
                # A reviewed equivalence has one stable canonical target unit.
                converted = convert(quantity, conversion.target.normalized().unit, conversion)
                if converted is not None:
                    quantity = converted.normalized()
            key = (need.key, quantity.unit)
            amount, production_ids, recipe_ids, need_ids = groups.setdefault(key, [Decimal(0), set(), set(), set()])
            groups[key][0] = amount + quantity.value
            production_ids.add(need.production_id)
            recipe_ids.update(need.recipe_ids)
            need_ids.add(need.id)
    return tuple(Group(key, Quantity(values[0], unit), tuple(sorted(values[1])), tuple(sorted(values[2])), tuple(sorted(values[3])))
                 for (key, unit), values in sorted(groups.items()))


@dataclass(frozen=True)
class RetainedItem:
    """Persistent quantities are in one canonical unit; checked is derived."""
    id: str
    required: Quantity
    purchased: Quantity
    manual: bool = False
    active: bool = True

    def __post_init__(self):
        if self.required.unit != self.purchased.unit:
            raise InventoryConflict('ITEM_UNIT_CONFLICT')

    @property
    @decimal_context
    def outstanding(self) -> Quantity:
        return Quantity(max(Decimal(0), self.required.value-self.purchased.value), self.required.unit)

    @property
    def checked(self) -> bool:
        return self.purchased.value >= self.required.value


def reconcile(previous: RetainedItem, required: Quantity | None) -> RetainedItem:
    if previous.manual:
        return previous
    if required is None:
        return replace(previous, required=Quantity(Decimal(0), previous.required.unit), active=False)
    if required.unit != previous.required.unit:
        raise InventoryConflict('ITEM_UNIT_CONFLICT')
    return replace(previous, required=required, active=True)


def section_for(category: str, override: str | None = None, sections: tuple[str, ...] = DEFAULT_SECTIONS) -> str:
    if override is not None:
        if override not in sections:
            raise InventoryConflict('INVALID_STORE_SECTION')
        return override
    return category if category in sections else 'miscellaneous'


def route_groups(groups: Iterable[Group], categories: Mapping[StockKey, str],
                 overrides: Mapping[StockKey, str] | None = None,
                 sections: tuple[str, ...] = DEFAULT_SECTIONS) -> dict[str, tuple[Group, ...]]:
    if len(set(sections)) != len(sections) or 'miscellaneous' not in sections:
        raise InventoryConflict('INVALID_STORE_SECTIONS')
    buckets = {section: [] for section in sections}
    for group in groups:
        section = section_for(categories.get(group.key, 'miscellaneous'), (overrides or {}).get(group.key), sections)
        buckets[section].append(group)
    # Locale-sensitive name sorting belongs to clients, not identity/allocation.
    return {section: tuple(sorted(bucket, key=lambda group: (group.key, group.required.unit))) for section, bucket in buckets.items()}

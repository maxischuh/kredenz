"""Deterministic stock reservations through exclusive consumption windows.

An unknown expiry is not a nonperishable declaration. Storage confirmation and
an explicit deadline policy are independent. Processing never resets a deadline.
"""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext
from typing import Iterable, Mapping

from .quantities import Conversion, InventoryConflict, Quantity, convert, decimal_context, nonnegative


@dataclass(frozen=True, order=True)
class StockKey:
    kind: str
    identity: str
    state: str

    def __post_init__(self):
        if self.kind not in ('ingredient', 'component', 'recipe') or not self.identity or not self.state:
            raise InventoryConflict('INVALID_STOCK_IDENTITY')


def aware(value: datetime):
    if value.tzinfo is None or value.utcoffset() is None:
        raise InventoryConflict('TIMEZONE_REQUIRED')


@dataclass(frozen=True)
class Need:
    id: str
    production_id: str
    key: StockKey
    quantity: Quantity
    needed_at: datetime
    consumption_end: datetime
    recipe_ids: tuple[str, ...] = ()
    event_id: str | None = None

    def __post_init__(self):
        aware(self.needed_at)
        aware(self.consumption_end)
        if not self.id or not self.production_id or self.consumption_end <= self.needed_at:
            raise InventoryConflict('INVALID_CONSUMPTION_WINDOW')


@dataclass(frozen=True)
class Lot:
    id: str
    key: StockKey
    quantity: Quantity
    available_at: datetime
    use_by: datetime | None = None
    deadline_policy: str = 'unknown'
    storage_confirmed: bool = False
    status: str = 'available'
    best_before: datetime | None = None
    thawing_required: bool = False

    def __post_init__(self):
        if not self.id:
            raise InventoryConflict('INVALID_LOT')
        aware(self.available_at)
        for value in (self.use_by, self.best_before):
            if value is not None:
                aware(value)
        if self.deadline_policy not in ('exclusive', 'not_required', 'unknown'):
            raise InventoryConflict('INVALID_DEADLINE_POLICY')
        if (self.deadline_policy == 'exclusive') != (self.use_by is not None):
            raise InventoryConflict('INVALID_DEADLINE_POLICY')
        if self.status not in ('available', 'consumed', 'discarded', 'quarantined'):
            raise InventoryConflict('INVALID_LOT_STATUS')


@dataclass(frozen=True)
class Reservation:
    lot_id: str
    need_id: str
    quantity: Decimal  # Always in the lot's original unit.

    def __post_init__(self):
        nonnegative(self.quantity, positive=True)


@dataclass(frozen=True)
class Allocation:
    lot_id: str
    need_id: str
    production_id: str
    lot_quantity: Quantity
    assigned: Quantity


@dataclass(frozen=True)
class AllocationResult:
    allocations: tuple[Allocation, ...]
    remaining: Mapping[str, Quantity]
    rejected: Mapping[str, tuple[tuple[str, str], ...]]


def rejection(lot: Lot, need: Need) -> str | None:
    if lot.status != 'available':
        return 'LOT_UNAVAILABLE'
    if not lot.storage_confirmed:
        return 'LOT_STORAGE_UNCONFIRMED'
    if lot.deadline_policy == 'unknown':
        return 'LOT_DEADLINE_UNKNOWN'
    if lot.thawing_required:
        return 'LOT_THAW_UNREVIEWED'
    if lot.available_at > need.needed_at:
        return 'LOT_NOT_READY'
    # consumption_end is exclusive: an expiry exactly at that boundary is valid.
    # A point consumption is represented by a nonempty interval, never by [t,t).
    if lot.use_by is not None and lot.use_by < need.consumption_end:
        return 'LOT_EXPIRES_BEFORE_CONSUMPTION'
    return None


@decimal_context
def allocate(needs: Iterable[Need], lots: Iterable[Lot], reservations: Iterable[Reservation] = (),
             conversions: Mapping[StockKey, Conversion] | None = None) -> AllocationResult:
    needs, lots, reservations = tuple(needs), tuple(lots), tuple(reservations)
    if len({need.id for need in needs}) != len(needs) or len({lot.id for lot in lots}) != len(lots):
        raise InventoryConflict('DUPLICATE_STOCK_INPUT')
    by_id = {lot.id: lot for lot in lots}
    available = {lot.id: lot.quantity.value for lot in lots}
    seen = set()
    for reservation in reservations:
        if reservation.lot_id not in by_id or (reservation.lot_id, reservation.need_id) in seen:
            raise InventoryConflict('INVALID_RESERVATION')
        seen.add((reservation.lot_id, reservation.need_id))
        # Fixed reservations for supplied needs are credited below. Reservations
        # for other needs keep their stock without reducing this calculation's demand.
        available[reservation.lot_id] -= reservation.quantity
        if available[reservation.lot_id] < 0:
            raise InventoryConflict('STOCK_OVERALLOCATED')
    assignments, remaining, rejected = [], {}, {}
    needs_by_id = {need.id: need for need in needs}
    fixed_remaining = {need.id: need.quantity.value for need in needs}
    for reservation in sorted(reservations, key=lambda row: (row.need_id, row.lot_id)):
        need = needs_by_id.get(reservation.need_id)
        if need is None:
            continue
        lot = by_id[reservation.lot_id]
        reason = rejection(lot, need)
        amount = convert(Quantity(reservation.quantity, lot.quantity.unit), need.quantity.unit, (conversions or {}).get(need.key))
        if lot.key != need.key or reason or amount is None:
            raise InventoryConflict('RESERVATION_INVALID', need_id=need.id, lot_id=lot.id, reason=reason or 'LOT_UNIT_UNRESOLVED')
        if amount.value > fixed_remaining[need.id]:
            raise InventoryConflict('RESERVATION_EXCEEDS_DEMAND', need_id=need.id, lot_id=lot.id)
        fixed_remaining[need.id] -= amount.value
        assignments.append(Allocation(lot.id, need.id, need.production_id, Quantity(reservation.quantity, lot.quantity.unit), amount))
    # Nonperishables follow known deadlines; IDs break ties independently of locale.
    ordered = sorted(lots, key=lambda lot: (lot.use_by is None, lot.use_by or lot.available_at, lot.id))
    with localcontext() as context:
        context.prec = 40
        for need in sorted(needs, key=lambda need: (need.needed_at, need.consumption_end, need.id)):
            left = fixed_remaining[need.id]
            failures = []
            for lot in ordered:
                if lot.key != need.key or available[lot.id] == 0 or left == 0:
                    continue
                reason = rejection(lot, need)
                if reason:
                    failures.append((lot.id, reason))
                    continue
                conversion = (conversions or {}).get(need.key)
                amount = convert(Quantity(available[lot.id], lot.quantity.unit), need.quantity.unit, conversion)
                if amount is None:
                    failures.append((lot.id, 'LOT_UNIT_UNRESOLVED'))
                    continue
                assigned = min(left, amount.value)
                used = convert(Quantity(assigned, need.quantity.unit), lot.quantity.unit, conversion)
                assert used is not None
                # When consuming a whole lot, retain its exact quantity even if a
                # confirmed ratio has a repeating decimal representation.
                used_value = available[lot.id] if assigned == amount.value else min(used.value, available[lot.id])
                assignments.append(Allocation(lot.id, need.id, need.production_id,
                                              Quantity(used_value, lot.quantity.unit), Quantity(assigned, need.quantity.unit)))
                available[lot.id] -= used_value
                left -= assigned
            remaining[need.id] = Quantity(left, need.quantity.unit)
            rejected[need.id] = tuple(failures)
    return AllocationResult(tuple(assignments), remaining, rejected)

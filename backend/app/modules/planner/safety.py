"""Validate explicit histories, exclusive deadlines and storage capacities.

No duration or temperature rule is inferred. A reviewed rule is provenance,
not permission to reset an input deadline. Quantities use one confirmed unit
per storage resource; unknown or incompatible capacity cannot certify safety.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from typing import Literal


def instant(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError('An offset-aware instant is required')
    return value.astimezone(timezone.utc)


def positive(value: Decimal) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
        raise ValueError('A positive finite Decimal quantity is required')
    return value


@dataclass(frozen=True)
class History:
    id: str
    available_at: datetime
    deadline_policy: Literal['unknown', 'exclusive', 'not_required']
    use_by: datetime | None
    rule_source: str
    storage_confirmed: bool
    prepared_at: datetime | None = None
    opened_at: datetime | None = None
    cooled_at: datetime | None = None
    frozen_at: datetime | None = None
    thawed_at: datetime | None = None
    freezing_suitable: bool | None = None
    thawing_confirmed: bool = False

    def __post_init__(self):
        if not self.id or self.deadline_policy not in ('unknown', 'exclusive', 'not_required'):
            raise ValueError('An identity and explicit deadline policy are required')
        object.__setattr__(self,'available_at',instant(self.available_at))
        for name in ('use_by','prepared_at','opened_at','cooled_at','frozen_at','thawed_at'):
            value = getattr(self,name)
            if value is not None:
                object.__setattr__(self,name,instant(value))
        if (self.deadline_policy == 'exclusive') != (self.use_by is not None):
            raise ValueError('Only an exclusive deadline specifies use_by')


@dataclass(frozen=True)
class Consumption:
    id: str
    at: datetime
    input_ids: tuple[str, ...]

    def __post_init__(self):
        object.__setattr__(self,'at',instant(self.at))
        if not self.id or not self.input_ids or len(set(self.input_ids)) != len(self.input_ids):
            raise ValueError('A consumption identity and distinct input histories are required')


@dataclass(frozen=True)
class Storage:
    id: str
    capacity: Decimal | None
    unit: str
    confirmed: bool
    states: tuple[str, ...] = ()
    capabilities_confirmed: bool = False
    capabilities_rule_source: str = ''

    def __post_init__(self):
        if not self.id or not self.unit:
            raise ValueError('A storage identity and unit are required')
        if self.capacity is not None:
            positive(self.capacity)


@dataclass(frozen=True)
class Hold:
    id: str
    storage_id: str
    quantity: Decimal | Fraction
    unit: str
    start: datetime
    end: datetime
    state: str | None = None

    def __post_init__(self):
        if isinstance(self.quantity,Fraction):
            if self.quantity <= 0:
                raise ValueError('A positive quantity is required')
        else:
            positive(self.quantity)
        object.__setattr__(self,'start',instant(self.start))
        object.__setattr__(self,'end',instant(self.end))
        if self.state is not None and self.state not in ('ambient','chilled','frozen'):
            raise ValueError('A known storage state is required')
        if not self.id or not self.storage_id or not self.unit or self.start >= self.end:
            raise ValueError('An identified, nonempty storage interval is required')


@dataclass(frozen=True, order=True)
class SafetyConflict:
    code: str
    subject_id: str
    reason: str
    related_id: str = ''



def storage_amount(quantity, source, target):
    if source == target:
        return Fraction(quantity)
    factors = {'g':('mass',1),'kg':('mass',1000),'ml':('volume',1),'l':('volume',1000)}
    first,last = factors.get(source),factors.get(target)
    if first is None or last is None or first[0] != last[0]:
        return None
    return Fraction(quantity)*Fraction(first[1],last[1])


def validate(histories: tuple[History, ...], consumptions: tuple[Consumption, ...],
             storages: tuple[Storage, ...] = (), holds: tuple[Hold, ...] = ()) -> tuple[SafetyConflict, ...]:
    inputs, spaces = {row.id: row for row in histories}, {row.id: row for row in storages}
    if len(inputs) != len(histories) or len(spaces) != len(storages) or len({row.id for row in consumptions}) != len(consumptions) or len({row.id for row in holds}) != len(holds):
        raise ValueError('Safety identities must be unique within their kind')
    conflicts = set()
    for row in histories:
        def issue(reason):
            conflicts.add(SafetyConflict('NEEDS_REVIEW', row.id, reason))
        if not row.storage_confirmed or not row.rule_source.strip():
            issue('STORAGE_UNCONFIRMED')
        if row.deadline_policy == 'unknown':
            issue('DEADLINE_UNKNOWN')
        if row.prepared_at is not None and row.prepared_at > row.available_at:
            issue('PREPARATION_AFTER_AVAILABILITY')
        if row.cooled_at is not None and (row.prepared_at is None or row.cooled_at < row.prepared_at or row.cooled_at > row.available_at):
            issue('COOLING_HISTORY')
        if row.frozen_at is not None:
            if row.freezing_suitable is not True:
                issue('FREEZING_SUITABILITY')
            if row.cooled_at is None or row.frozen_at < row.cooled_at:
                issue('FREEZING_HISTORY')
        if row.thawed_at is not None:
            if not row.thawing_confirmed:
                issue('THAWING_UNCONFIRMED')
            if row.frozen_at is None or row.thawed_at < row.frozen_at or row.thawed_at > row.available_at:
                issue('THAWING_HISTORY')
        if row.use_by is not None:
            for name, value in (('PREPARATION', row.prepared_at), ('OPENING', row.opened_at),
                                ('COOLING', row.cooled_at), ('FREEZING', row.frozen_at), ('THAWING', row.thawed_at)):
                if value is not None and value >= row.use_by:
                    conflicts.add(SafetyConflict('EXPIRY', row.id, name))
    for consumption in consumptions:
        for id in consumption.input_ids:
            row = inputs.get(id)
            if row is None:
                conflicts.add(SafetyConflict('NEEDS_REVIEW', consumption.id, 'INPUT_HISTORY_MISSING', id))
                continue
            if consumption.at < row.available_at:
                conflicts.add(SafetyConflict('TIME_WINDOW', consumption.id, 'INPUT_NOT_AVAILABLE', id))
            if row.frozen_at is not None and (row.thawed_at is None or consumption.at < row.thawed_at):
                conflicts.add(SafetyConflict('NEEDS_REVIEW', consumption.id, 'INPUT_NOT_THAWED', id))
            if row.use_by is not None and consumption.at >= row.use_by:
                conflicts.add(SafetyConflict('EXPIRY', consumption.id, 'CONSUMPTION', id))
    for hold in holds:
        space = spaces.get(hold.storage_id)
        if space is None or not space.confirmed or space.capacity is None:
            conflicts.add(SafetyConflict('NEEDS_REVIEW', hold.id, 'STORAGE_CAPACITY_UNKNOWN', hold.storage_id))
        elif hold.state is not None and (hold.state not in space.states or not space.capabilities_confirmed or not space.capabilities_rule_source.strip()):
            conflicts.add(SafetyConflict('NEEDS_REVIEW',hold.id,'STORAGE_CAPABILITY_UNCONFIRMED',hold.storage_id))
        if space is not None and storage_amount(hold.quantity,hold.unit,space.unit) is None:
            conflicts.add(SafetyConflict('NEEDS_REVIEW', hold.id, 'STORAGE_UNIT_UNCONFIRMED', hold.storage_id))
    for space in storages:
        if not space.confirmed or space.capacity is None:
            continue
        assigned = [row for row in holds if row.storage_id == space.id and storage_amount(row.quantity,row.unit,space.unit) is not None]
        # Sweep half-open events; do not compare every pair of long storage
        # holds or repeatedly sum their full quantities at every event boundary.
        events = sorted((at,order,row.id,row) for row in assigned for at,order in ((row.end,0),(row.start,1)))
        total, states = Fraction(0), {}
        for _, order, _, row in events:
            if order == 0:
                total -= storage_amount(row.quantity,row.unit,space.unit)
                states[row.state] -= 1
                if states[row.state] == 0:
                    del states[row.state]
                continue
            total += storage_amount(row.quantity,row.unit,space.unit)
            states[row.state] = states.get(row.state,0)+1
            if len(states) > 1:
                conflicts.add(SafetyConflict('EQUIPMENT',space.id,'STORAGE_STATE_CONFLICT',space.id))
                conflicts.add(SafetyConflict('EQUIPMENT',row.id,'STORAGE_STATE_CONFLICT',space.id))
            if total > Fraction(space.capacity):
                conflicts.add(SafetyConflict('EQUIPMENT',space.id,'STORAGE_CAPACITY',space.id))
                conflicts.add(SafetyConflict('EQUIPMENT',row.id,'STORAGE_CAPACITY',space.id))
    return tuple(sorted(conflicts))

"""Project tracked physical occupancy without executing planned consumption.

Untracked household occupancy is excluded from the separately reviewed budget.
Tracked actual food occupies that budget until explicit actual disposal/use or
an eligible future planned use. Past calendar entries cannot free real stock.
"""
from dataclasses import dataclass
from datetime import datetime,timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Literal
from .safety import Hold,SafetyConflict,instant,positive


@dataclass(frozen=True)
class PhysicalOutput:
    id: str
    remaining: Decimal
    status: Literal['available','quarantined','consumed','discarded']
    storage_id: str | None
    space_quantity: Decimal | None
    unit: str | None
    state: Literal['ambient','chilled','frozen'] | None
    since: datetime
    reviewed_quantity: Decimal | None
    quantity_mode: Literal['fixed','linear_remaining'] = 'fixed'
    not_required_confirmed: bool = False
    reviewed: bool = False
    rule_source: str = ''

    def __post_init__(self):
        if not self.id or not isinstance(self.remaining,Decimal) or not self.remaining.is_finite() or self.remaining < 0:
            raise ValueError('A physical identity and nonnegative remaining quantity are required')
        if self.status not in ('available','quarantined','consumed','discarded') or self.quantity_mode not in ('fixed','linear_remaining'):
            raise ValueError('Use known physical status and capacity scaling')
        object.__setattr__(self,'since',instant(self.since))
        if self.space_quantity is not None:
            positive(self.space_quantity)
        if self.reviewed_quantity is not None:
            positive(self.reviewed_quantity)


@dataclass(frozen=True)
class PlannedUse:
    id: str
    output_id: str
    at: datetime
    quantity: Decimal
    boundary: Literal['point','end'] = 'point'

    def __post_init__(self):
        if not self.id or not self.output_id or self.boundary not in ('point','end'):
            raise ValueError('Use and physical output identities are required')
        positive(self.quantity)
        object.__setattr__(self,'at',instant(self.at))


@dataclass(frozen=True)
class Projection:
    holds: tuple[Hold,...]
    conflicts: tuple[SafetyConflict,...]


def project(outputs: tuple[PhysicalOutput,...],uses: tuple[PlannedUse,...],*,now: datetime,start: datetime,end: datetime,limit=20000) -> Projection:
    now,start,end = instant(now),instant(start),instant(end)
    if start >= end or isinstance(limit,bool) or not isinstance(limit,int) or limit < 1:
        raise ValueError('A nonempty horizon and positive work bound are required')
    if len({row.id for row in outputs}) != len(outputs) or len({row.id for row in uses}) != len(uses):
        raise ValueError('Physical output and use identities must be unique')
    if len(outputs)+len(uses) > limit:
        return Projection((),(SafetyConflict('SEARCH_LIMIT','','ACTUAL_STORAGE_WORK_LIMIT'),))
    by_id = {row.id:row for row in outputs}
    grouped = {row.id:[] for row in outputs}
    conflicts,holds = set(),[]
    for use in uses:
        if use.output_id not in by_id:
            conflicts.add(SafetyConflict('NEEDS_REVIEW',use.id,'ACTUAL_OUTPUT_MISSING',use.output_id))
        else:
            grouped[use.output_id].append(use)
    for row in sorted(outputs,key=lambda value:value.id):
        if row.remaining == 0 or row.status in ('discarded','consumed'):
            if grouped[row.id]:
                conflicts.add(SafetyConflict('NEEDS_REVIEW',row.id,'ACTUAL_FOOD_UNAVAILABLE'))
            continue
        if not row.reviewed or not row.rule_source.strip():
            conflicts.add(SafetyConflict('NEEDS_REVIEW',row.id,'ACTUAL_STORAGE_UNREVIEWED'))
            continue
        events,left = [],Fraction(row.remaining)
        for use in sorted(grouped[row.id],key=lambda value:(value.at,value.id)):
            if row.status != 'available':
                conflicts.add(SafetyConflict('NEEDS_REVIEW',use.id,'ACTUAL_FOOD_UNAVAILABLE',row.id))
                continue
            if use.at < now:
                conflicts.add(SafetyConflict('NEEDS_REVIEW',use.id,'ACTUAL_USE_OVERDUE',row.id))
                continue
            if use.at < row.since:
                conflicts.add(SafetyConflict('TIME_WINDOW',use.id,'ACTUAL_USE_BEFORE_STORAGE',row.id))
                continue
            if use.quantity > left:
                conflicts.add(SafetyConflict('NEEDS_REVIEW',use.id,'ACTUAL_STOCK_OVERALLOCATED',row.id))
                continue
            left -= Fraction(use.quantity)
            events.append((use.at+timedelta(microseconds=1) if use.boundary == 'point' else use.at,left))
        if row.not_required_confirmed:
            if row.storage_id is not None or any(value is not None for value in (row.space_quantity,row.unit,row.state)):
                conflicts.add(SafetyConflict('NEEDS_REVIEW',row.id,'ACTUAL_STORAGE_CONFLICT'))
            continue
        if not row.storage_id or row.space_quantity is None or not row.unit or row.state not in ('ambient','chilled','frozen'):
            conflicts.add(SafetyConflict('NEEDS_REVIEW',row.id,'ACTUAL_STORAGE_UNKNOWN'))
            continue
        if row.quantity_mode == 'linear_remaining' and (row.reviewed_quantity is None or row.remaining > row.reviewed_quantity):
            conflicts.add(SafetyConflict('NEEDS_REVIEW',row.id,'ACTUAL_STORAGE_RECOUNT_REVIEW'))
            continue
        left,boundary = Fraction(row.remaining),max(start,row.since)
        # Last event wins when several uses occur at the same instant.
        points = dict(events)
        points[end] = left if not events else events[-1][1]
        for at,after in sorted(points.items()):
            if at <= boundary:
                left = after
                continue
            if boundary >= end:
                break
            if left:
                amount = Fraction(row.space_quantity) if row.quantity_mode == 'fixed' else Fraction(row.space_quantity)*left/Fraction(row.reviewed_quantity)
                holds.append(Hold('actual:'+row.id+':'+str(len(holds)),row.storage_id,amount,row.unit,boundary,min(at,end),row.state))
            boundary,left = at,after
        if len(holds) > limit:
            return Projection((),(SafetyConflict('SEARCH_LIMIT',row.id,'ACTUAL_STORAGE_HOLD_LIMIT'),))
    return Projection(tuple(holds),tuple(sorted(conflicts)))

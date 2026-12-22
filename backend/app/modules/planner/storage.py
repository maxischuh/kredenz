"""Explicit full-batch storage movements and reviewed remaining-serving space."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction

from .batches import Batch
from .safety import Hold, SafetyConflict, instant, positive


@dataclass(frozen=True)
class Milestone:
    start: datetime
    end: datetime

    def __post_init__(self):
        object.__setattr__(self,'start',instant(self.start))
        object.__setattr__(self,'end',instant(self.end))
        if self.start > self.end:
            raise ValueError('A milestone cannot end before it starts')


@dataclass(frozen=True)
class Action:
    storage_id: str
    quantity: Decimal
    unit: str
    state: str
    start_step: str
    start_boundary: str = 'end'
    end_step: str | None = None
    end_boundary: str = 'end'
    quantity_mode: str = 'fixed'

    def __post_init__(self):
        positive(self.quantity)
        if not self.storage_id or not self.unit or not self.start_step or self.state not in ('ambient','chilled','frozen'):
            raise ValueError('An identified storage action with explicit state/unit is required')
        if self.start_boundary not in ('start','end') or self.end_boundary not in ('start','end') or self.quantity_mode not in ('fixed','linear_remaining'):
            raise ValueError('Use explicit milestone boundaries and a known space rule')


@dataclass(frozen=True)
class Phases:
    prepared_step: str
    defined_keys: frozenset[str]
    actions: tuple[Action, ...]
    cooled_step: str | None = None
    frozen_step: str | None = None
    thawed_step: str | None = None
    cooling_latest_at: datetime | None = None
    cooling_not_required_confirmed: bool = False


def covers(intervals, start, end):
    cursor = start
    for left,right in sorted(intervals):
        if right <= cursor:
            continue
        if left > cursor:
            return False
        cursor = max(cursor,right)
        if cursor >= end:
            return True
    return cursor >= end


def build(batch_id: str, batch: Batch, maximum_servings: Decimal, milestones: dict[str,Milestone], phases: Phases):
    positive(maximum_servings)
    if not batch.shares or sum((Fraction(share.servings) for share in batch.shares),Fraction(0)) != Fraction(batch.servings):
        raise ValueError('A batch needs complete positive serving shares')
    if len(phases.actions) > 100:
        return (), (SafetyConflict('SEARCH_LIMIT',batch_id,'STORAGE_ACTION_LIMIT'),)
    conflicts, holds = set(), []

    def issue(code, reason, related=''):
        conflicts.add(SafetyConflict(code,batch_id,reason,related))

    prepared = milestones.get(phases.prepared_step)
    if prepared is None:
        return (), (SafetyConflict('NEEDS_REVIEW',batch_id,'HANDLING_STEP_MISSING',phases.prepared_step),)
    last = max(share.at for share in batch.shares)+timedelta(microseconds=1)
    selected = {}
    for key in ('cooled_step','frozen_step','thawed_step'):
        name = getattr(phases,key)
        selected[key] = milestones.get(name) if name else None
        if name is not None and name not in phases.defined_keys:
            issue('NEEDS_REVIEW','HANDLING_STEP_MISSING',name)
    cooled,frozen,thawed = (selected[key] for key in ('cooled_step','frozen_step','thawed_step'))
    if cooled:
        if cooled.start < prepared.end:
            issue('TIME_WINDOW','COOLING_BEFORE_PREPARATION')
        if phases.cooling_latest_at is None:
            issue('NEEDS_REVIEW','COOLING_DEADLINE_UNKNOWN')
        elif cooled.end > instant(phases.cooling_latest_at):
            issue('TIME_WINDOW','COOLING_DEADLINE')
    if frozen:
        if not cooled and not phases.cooling_not_required_confirmed:
            issue('NEEDS_REVIEW','COOLING_HISTORY')
        if frozen.start < (cooled.end if cooled else prepared.end):
            issue('TIME_WINDOW','FREEZING_BEFORE_READY')
    if thawed and (frozen is None or thawed.start < frozen.end):
        issue('TIME_WINDOW','THAWING_BEFORE_FREEZING')
    for index,action in enumerate(phases.actions):
        source = milestones.get(action.start_step)
        if source is None:
            if action.start_step not in phases.defined_keys:
                issue('NEEDS_REVIEW','STORAGE_STEP_MISSING',action.start_step)
            # A conditional storage branch without any consuming output was
            # omitted from this batch. It cannot reserve nonexistent food.
            continue
        start = getattr(source,action.start_boundary)
        target = milestones.get(action.end_step) if action.end_step else None
        if action.end_step and target is None and action.end_step not in phases.defined_keys:
            issue('NEEDS_REVIEW','STORAGE_STEP_MISSING',action.end_step)
            continue
        end = min(getattr(target,action.end_boundary) if target else last,last)
        if start >= last:
            continue
        if start >= end:
            issue('TIME_WINDOW','STORAGE_ACTION_ORDER',action.storage_id)
            continue
        cuts = sorted({start,end,*(share.at+timedelta(microseconds=1) for share in batch.shares if start < share.at+timedelta(microseconds=1) < end)})
        for part,(left,right) in enumerate(zip(cuts,cuts[1:])):
            remaining = Fraction(batch.servings)-sum((Fraction(share.servings) for share in batch.shares if share.at+timedelta(microseconds=1) <= left),Fraction(0))
            if remaining <= 0:
                continue
            amount = Fraction(action.quantity)
            if action.quantity_mode == 'linear_remaining':
                amount = amount*remaining/Fraction(maximum_servings)
            if len(holds) >= 20000:
                return (), (SafetyConflict('SEARCH_LIMIT',batch_id,'STORAGE_HOLD_LIMIT'),)
            holds.append(Hold(batch_id+':'+str(index)+':'+str(part),action.storage_id,amount,action.unit,left,right,action.state))
    intervals = sorted((max(hold.start,prepared.end),min(hold.end,last)) for hold in holds if hold.end > prepared.end and hold.start < last)
    cursor = None
    for start,end in intervals:
        if cursor is not None and start < cursor:
            issue('NEEDS_REVIEW','STORAGE_ACTION_OVERLAP')
        cursor = max(cursor,end) if cursor is not None else end
    if not covers(((hold.start,hold.end) for hold in holds),prepared.end,last):
        issue('NEEDS_REVIEW','STORAGE_HISTORY_GAP')
    if frozen and not covers(((hold.start,hold.end) for hold in holds if hold.state == 'frozen'),frozen.start,thawed.start if thawed else last):
        issue('NEEDS_REVIEW','FREEZER_SPACE_UNCONFIRMED')
    if thawed and not covers(((hold.start,hold.end) for hold in holds if hold.state == 'chilled'),thawed.start,last):
        issue('NEEDS_REVIEW','THAWING_SPACE_UNCONFIRMED')
    if thawed and any(hold.state == 'frozen' and hold.end > thawed.start for hold in holds):
        issue('NEEDS_REVIEW','REFREEZING_UNREVIEWED')
    return tuple(holds),tuple(sorted(conflicts))


@dataclass(frozen=True)
class Plan:
    batch_id: str
    batch: Batch
    maximum_servings: Decimal
    prepared_step: str
    phases: Phases | None = None
    legacy_location: tuple[str,Decimal,str,str | None] | None = None


def preview(plans: tuple[Plan, ...], milestones: dict[str,Milestone], spaces):
    """Pure timing validator reusable during bounded reference/CP-SAT search."""
    from .safety import validate
    holds,conflicts,by_batch = [],set(),{}
    for key,value in milestones.items():
        if ':' in key:
            prefix,stage = key.rsplit(':',1)
            by_batch.setdefault(prefix,{})[stage] = value
    for plan in plans:
        selected = by_batch.get(plan.batch_id,{})
        if plan.phases:
            assigned,failed = build(plan.batch_id,plan.batch,plan.maximum_servings,selected,plan.phases)
            holds.extend(assigned)
            conflicts.update(failed)
        elif plan.legacy_location:
            prepared = selected.get(plan.prepared_step)
            if prepared is None:
                conflicts.add(SafetyConflict('NEEDS_REVIEW',plan.batch_id,'HANDLING_STEP_MISSING',plan.prepared_step))
                continue
            end = max(share.at for share in plan.batch.shares)+timedelta(microseconds=1)
            if prepared.end < end:
                id,quantity,unit,state = plan.legacy_location
                holds.append(Hold(plan.batch_id+':legacy',id,quantity,unit,prepared.end,end,state))
        if len(holds) > 20000:
            return (), (SafetyConflict('SEARCH_LIMIT',plan.batch_id,'STORAGE_HOLD_LIMIT'),)
    conflicts.update(validate((),(),tuple(spaces),tuple(holds)))
    return tuple(holds),tuple(sorted(conflicts))

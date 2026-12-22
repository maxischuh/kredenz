"""Bounded deterministic resource scheduling with explicit cook availability.

Times are integer planning ticks (minutes in the HTTP adapter). Intervals are
half-open. Equipment is shared by identity, not by a step's display name/mode.
"""
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations


def integer(value, *, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError('A bounded nonnegative integer is required')
    return value


@dataclass(frozen=True, order=True)
class Window:
    start: int
    end: int

    def __post_init__(self):
        if isinstance(self.start, bool) or isinstance(self.end, bool) or not isinstance(self.start, int) or not isinstance(self.end, int) or self.start >= self.end:
            raise ValueError('A nonempty integer half-open window is required')


@dataclass(frozen=True)
class Resource:
    id: str
    capacity: int
    windows: tuple[Window, ...] | None = None

    def __post_init__(self):
        integer(self.capacity, minimum=1)
        if not self.id:
            raise ValueError('A resource identity is required')


@dataclass(frozen=True)
class Cook:
    id: str
    windows: tuple[Window, ...]

    def __post_init__(self):
        if not self.id:
            raise ValueError('A cook identity is required')


@dataclass(frozen=True)
class ResourceUse:
    resource_id: str
    units: int = 1

    def __post_init__(self):
        integer(self.units, minimum=1)
        if not self.resource_id:
            raise ValueError('A resource identity is required')


@dataclass(frozen=True)
class Step:
    id: str
    production_id: str
    duration: int
    predecessors: tuple[str, ...]
    resources: tuple[ResourceUse, ...]
    active_cooks: int
    earliest_start: int
    latest_end: int
    output: str | None = None

    def __post_init__(self):
        integer(self.duration)
        integer(self.active_cooks)
        if not self.id or not self.production_id:
            raise ValueError('Stable step and production identities are required')
        if not isinstance(self.earliest_start, int) or isinstance(self.earliest_start, bool) or not isinstance(self.latest_end, int) or isinstance(self.latest_end, bool) or self.earliest_start > self.latest_end:
            raise ValueError('A valid integer step window is required')
        if len(set(self.predecessors)) != len(self.predecessors) or len({use.resource_id for use in self.resources}) != len(self.resources):
            raise ValueError('Dependencies and resource requirements must be unique')
        if self.duration == 0 and (self.active_cooks or self.resources):
            raise ValueError('A zero-duration milestone cannot reserve labor or equipment')


@dataclass(frozen=True)
class Booking:
    resource_id: str
    start: int
    end: int
    units: int = 1
    source_id: str = ''

    def __post_init__(self):
        Window(self.start, self.end)
        integer(self.units, minimum=1)


@dataclass(frozen=True)
class Placement:
    step_id: str
    production_id: str
    start: int
    end: int
    cook_ids: tuple[str, ...]
    resources: tuple[ResourceUse, ...]


@dataclass(frozen=True, order=True)
class ScheduleConflict:
    code: str
    step_id: str = ''
    resource_id: str = ''
    reason: str = ''


@dataclass(frozen=True)
class ScheduleResult:
    placements: tuple[Placement, ...]
    conflicts: tuple[ScheduleConflict, ...]
    elapsed_minutes: int | None
    person_minutes: int | None
    attempts: int
    search_complete: bool


class LimitReached(Exception):
    pass


def overlaps(start, end, other_start, other_end):
    return start < other_end and other_start < end


def fits_capacity(start, end, units, capacity, bookings):
    if start == end:
        return True
    points = {start}
    points.update(booking.start for booking in bookings if start < booking.start < end)
    return all(units+sum(booking.units for booking in bookings if booking.start <= point < booking.end) <= capacity for point in points)


def schedule(steps: tuple[Step, ...], resources: tuple[Resource, ...], cooks: tuple[Cook, ...], *,
             bookings: tuple[Booking, ...] = (), cook_bookings: tuple[Booking, ...] = (),
             search_limit: int = 10000, event_starts: tuple[int, ...] = (), validate=None) -> ScheduleResult:
    integer(search_limit, minimum=1)
    if len(event_starts) > 20000 or any(isinstance(value,bool) or not isinstance(value,int) for value in event_starts):
        raise ValueError('Provide at most 20000 integer scheduling events')
    event_starts = tuple(sorted(set(event_starts)))
    if search_limit > 100000:
        raise ValueError('Scheduling search limit cannot exceed 100000')
    by_id, equipment, people = {step.id: step for step in steps}, {row.id: row for row in resources}, {row.id: row for row in cooks}
    if len(by_id) != len(steps) or len(equipment) != len(resources) or len(people) != len(cooks):
        raise ValueError('Scheduling identities must be unique within their kind')
    conflicts = set()
    children, indegree = defaultdict(list), {}
    for step in steps:
        indegree[step.id] = len(step.predecessors)
        for previous in step.predecessors:
            if previous not in by_id:
                conflicts.add(ScheduleConflict('DEPENDENCY_MISSING', step.id, reason=previous))
            children[previous].append(step.id)
        if step.duration > step.latest_end-step.earliest_start:
            conflicts.add(ScheduleConflict('TIME_WINDOW', step.id, reason='DURATION'))
        if step.active_cooks > len(people):
            conflicts.add(ScheduleConflict('NEEDS_REVIEW' if not people else 'TIME_WINDOW', step.id, reason='COOK_CAPACITY'))
        for use in step.resources:
            if use.resource_id not in equipment:
                conflicts.add(ScheduleConflict('NEEDS_REVIEW', step.id, use.resource_id, 'UNKNOWN_RESOURCE'))
            elif use.units > equipment[use.resource_id].capacity:
                conflicts.add(ScheduleConflict('EQUIPMENT', step.id, use.resource_id, 'CAPACITY'))
    ready = sorted(id for id, count in indegree.items() if count == 0)
    topological = []
    while ready:
        id = ready.pop()
        topological.append(id)
        for child in children[id]:
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
    if not any(conflict.code == 'DEPENDENCY_MISSING' for conflict in conflicts):
        for id, count in indegree.items():
            if count:
                conflicts.add(ScheduleConflict('CYCLE', id))
    resource_bookings, labor_bookings = defaultdict(list), defaultdict(list)
    for rows, definitions, target in ((bookings, equipment, resource_bookings), (cook_bookings, people, labor_bookings)):
        for booking in rows:
            if booking.resource_id not in definitions:
                conflicts.add(ScheduleConflict('NEEDS_REVIEW', resource_id=booking.resource_id, reason='UNKNOWN_BOOKING_RESOURCE'))
            target[booking.resource_id].append(booking)
        for id, assigned in target.items():
            capacity = equipment[id].capacity if definitions is equipment and id in equipment else 1
            if not all(fits_capacity(row.start, row.end, 0, capacity, assigned) for row in assigned):
                conflicts.add(ScheduleConflict('BOOKING_CONFLICT', resource_id=id))
    if conflicts:
        return ScheduleResult((), tuple(sorted(conflicts)), None, None, 0, True)
    if not steps:
        return ScheduleResult((), (), 0, 0, 0, True)
    remaining_path = {}
    for id in reversed(topological):
        remaining_path[id] = by_id[id].duration+max((remaining_path[child] for child in children[id]), default=0)
    assigned, stack, attempts, failures = {}, [], 0, set()

    def tick(amount=1):
        nonlocal attempts
        attempts += amount
        if attempts > search_limit:
            raise LimitReached

    def alternatives():
        ready_steps = sorted((step for step in steps if step.id not in assigned and all(id in assigned for id in step.predecessors)),
                             key=lambda step: (-remaining_path[step.id], step.latest_end, step.id))
        for step in ready_steps:
            earliest = max(step.earliest_start, max((assigned[id].end for id in step.predecessors), default=step.earliest_start))
            latest = step.latest_end-step.duration
            starts = {earliest}
            starts.update(value for value in event_starts if earliest <= value <= latest)
            for use in step.resources:
                starts.update(row.end for row in resource_bookings[use.resource_id] if earliest <= row.end <= latest)
                windows = equipment[use.resource_id].windows
                if windows is not None:
                    starts.update(window.start for window in windows if earliest <= window.start <= latest)
            if step.active_cooks:
                for cook in cooks:
                    starts.update(window.start for window in cook.windows if earliest <= window.start <= latest)
                    starts.update(row.end for row in labor_bookings[cook.id] if earliest <= row.end <= latest)
            found = False
            for start in sorted(starts):
                tick()
                end = start+step.duration
                if start > latest:
                    continue
                if any((equipment[use.resource_id].windows is not None and not any(window.start <= start and end <= window.end for window in equipment[use.resource_id].windows)) or
                       not fits_capacity(start, end, use.units, equipment[use.resource_id].capacity, resource_bookings[use.resource_id]) for use in step.resources):
                    continue
                available = []
                for cook in cooks:
                    windows = [window for window in cook.windows if window.start <= start and end <= window.end]
                    if windows and not any(overlaps(start, end, row.start, row.end) for row in labor_bookings[cook.id]):
                        available.append((min(window.end for window in windows), cook.id))
                available.sort()
                if len(available) < step.active_cooks:
                    continue
                for ids in combinations((id for _, id in available), step.active_cooks):
                    tick()
                    found = True
                    yield step, Placement(step.id, step.production_id, start, end, tuple(sorted(ids)), step.resources)
            if not found:
                failures.add(ScheduleConflict('TIME_WINDOW', step.id, reason='RESOURCES_OR_COOKS'))

    frames = [alternatives()]
    try:
        while frames:
            try:
                step, placement = next(frames[-1])
            except StopIteration:
                frames.pop()
                if stack:
                    previous = stack.pop()
                    placed = assigned.pop(previous.id)
                    if placed.end > placed.start:
                        for use in previous.resources:
                            resource_bookings[use.resource_id].pop()
                        for cook_id in placed.cook_ids:
                            labor_bookings[cook_id].pop()
                continue
            assigned[step.id] = placement
            stack.append(step)
            if placement.end > placement.start:
                for use in step.resources:
                    resource_bookings[use.resource_id].append(Booking(use.resource_id, placement.start, placement.end, use.units, step.id))
                for cook_id in placement.cook_ids:
                    labor_bookings[cook_id].append(Booking(cook_id, placement.start, placement.end, 1, step.id))
            if len(assigned) == len(steps):
                if validate is not None:
                    tick(len(steps))
                result = tuple(sorted(assigned.values(), key=lambda row: (row.start, row.end, row.step_id)))
                rejected = validate(result) if validate is not None else ()
                if rejected:
                    failures.update(rejected)
                    if any(row.code == 'SEARCH_LIMIT' for row in rejected):
                        raise LimitReached
                    frames.append(iter(()))
                    continue
                return ScheduleResult(result, (), max(row.end for row in result)-min(row.start for row in result),
                                      sum(by_id[row.step_id].duration*len(row.cook_ids) for row in result), attempts, True)
            frames.append(alternatives())
    except LimitReached:
        return ScheduleResult((), tuple(sorted(failures | {ScheduleConflict('SEARCH_LIMIT')})), None, None, search_limit, False)
    return ScheduleResult((), tuple(sorted(failures)) or (ScheduleConflict('TIME_WINDOW'),), None, None, attempts, True)

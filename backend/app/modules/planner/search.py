"""Bounded iterative reference backtracking, independent of persistence/locale."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Callable


@dataclass(frozen=True)
class Candidate:
    id: str
    preference: Decimal | None = None

    def __post_init__(self):
        if not self.id or (self.preference is not None and (
            not isinstance(self.preference, Decimal) or not self.preference.is_finite() or not 0 <= self.preference <= 100)):
            raise ValueError('Provide a stable candidate identity and a known 0–100 preference or None')


@dataclass(frozen=True)
class Slot:
    id: str
    day: date
    name: str
    candidates: tuple[Candidate, ...]
    locked_id: str | None = None


@dataclass(frozen=True, order=True)
class Conflict:
    code: str
    slot_id: str = ''


@dataclass(frozen=True)
class Assignment:
    choices: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class SearchResult:
    assignments: tuple[Assignment, ...]
    conflicts: tuple[Conflict, ...]
    visited_nodes: int
    complete: bool


def enumerate_assignments(slots: tuple[Slot, ...], *, node_limit: int = 10000, distinct: bool = False,
                          validate: Callable[[Assignment], tuple[Conflict, ...]] | None = None) -> SearchResult:
    if isinstance(node_limit, bool) or not isinstance(node_limit, int) or not 1 <= node_limit <= 100000:
        raise ValueError('Search node limit must be an integer between 1 and 100000')
    if len({slot.id for slot in slots}) != len(slots) or any(not slot.id or not slot.name for slot in slots):
        raise ValueError('Slots require unique stable identities and nonempty names')
    prepared, conflicts = [], set()
    for slot in slots:
        if len({candidate.id for candidate in slot.candidates}) != len(slot.candidates):
            raise ValueError('Candidates must be unique within a slot')
        candidates = tuple(sorted(slot.candidates, key=lambda candidate: (
            -(candidate.preference if candidate.preference is not None else Decimal(0)), candidate.id)))
        if slot.locked_id is not None:
            candidates = tuple(candidate for candidate in candidates if candidate.id == slot.locked_id)
        if not candidates:
            conflicts.add(Conflict('LOCK_CONFLICT' if slot.locked_id is not None else 'NO_MATCH', slot.id))
        prepared.append((slot, candidates))
    if conflicts:
        return SearchResult((), tuple(sorted(conflicts)), 0, True)
    if not slots:
        return SearchResult((), (), 0, True)
    prepared.sort(key=lambda pair: (len(pair[1]), pair[0].day, pair[0].name, pair[0].id))
    indices, selected = [0]*len(prepared), [None]*len(prepared)
    depth, visited, complete, assignments, materialized = 0, 0, True, [], 0
    while depth >= 0:
        if depth == len(prepared):
            # Bound output work too: many almost-identical large assignments
            # must not multiply a small node budget into unbounded memory.
            if materialized+len(prepared) > node_limit:
                conflicts.add(Conflict('SEARCH_LIMIT'))
                complete = False
                break
            materialized += len(prepared)
            choices = tuple((slot.id, candidate.id) for slot, candidate in sorted(
                ((prepared[i][0], selected[i]) for i in range(len(prepared))),
                key=lambda pair: (pair[0].day, pair[0].name, pair[0].id)))
            assignment = Assignment(choices)
            rejected = validate(assignment) if validate else ()
            if rejected:
                conflicts.update(rejected)
            else:
                assignments.append(assignment)
            depth -= 1
            continue
        slot, candidates = prepared[depth]
        if indices[depth] >= len(candidates):
            indices[depth] = 0
            depth -= 1
            continue
        if visited >= node_limit:
            conflicts.add(Conflict('SEARCH_LIMIT'))
            complete = False
            break
        candidate = candidates[indices[depth]]
        indices[depth] += 1
        visited += 1
        if distinct and any(chosen.id == candidate.id for chosen in selected[:depth]):
            continue
        selected[depth] = candidate
        depth += 1
    return SearchResult(tuple(assignments), tuple(sorted(conflicts)), visited, complete)

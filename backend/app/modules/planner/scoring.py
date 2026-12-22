"""Pure 0–100 metrics; unknown inputs never become invented zero scores."""
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Literal, Mapping

Mode = Literal['balanced', 'diverse', 'efficient', 'quick']
METRICS = ('preference', 'nutrition', 'time', 'reuse', 'variety', 'waste')
DEFAULT_WEIGHTS = dict(zip(METRICS, (25, 20, 20, 15, 10, 10), strict=True))


def number(value: Decimal | int) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        raise ValueError('A finite nonnegative Decimal or integer is required')
    value = Decimal(value)
    if not value.is_finite() or value < 0:
        raise ValueError('A finite nonnegative Decimal or integer is required')
    return value


def ratio(numerator, denominator):
    if numerator is None or denominator is None:
        return None
    numerator, denominator = number(numerator), number(denominator)
    if denominator == 0:
        return None
    with localcontext() as context:
        context.prec = 40
        return min(Decimal(100), numerator*100/denominator)


def preference(scores: tuple[Decimal | None, ...]) -> Decimal | None:
    if not scores or any(score is None for score in scores):
        return None
    values = tuple(number(score) for score in scores)
    if any(value > 100 for value in values):
        raise ValueError('Preference scores must be at most 100')
    with localcontext() as context:
        context.prec = 40
        return sum(values, Decimal(0))/len(values)


@dataclass(frozen=True)
class PersonDay:
    protein: Decimal | None
    fibre: Decimal | None
    protein_target: Decimal | None
    fibre_target: Decimal | None
    complete: bool


def nutrition(days: tuple[PersonDay, ...]) -> Decimal | None:
    values = []
    for day in days:
        for actual, target in ((day.protein, day.protein_target), (day.fibre, day.fibre_target)):
            if target is None:
                continue
            if number(target) == 0:
                raise ValueError('Configured nutrition targets must be positive')
            if not day.complete or actual is None:
                return None
            values.append(ratio(actual, target))
    return preference(tuple(values))


def time_score(active_person_minutes, available_person_minutes):
    fraction = ratio(active_person_minutes, available_person_minutes)
    with localcontext() as context:
        context.prec = 40
        return None if fraction is None else Decimal(100)-fraction


def reuse(saved_operations, baseline_operations):
    if saved_operations is not None and baseline_operations is not None and number(saved_operations) > number(baseline_operations):
        raise ValueError('Saved preparation operations cannot exceed their baseline')
    return ratio(saved_operations, baseline_operations)


def variety(distinct_cuisines, dinners):
    return ratio(distinct_cuisines, dinners)


def waste(used_perishable_grams, purchased_perishable_grams):
    if used_perishable_grams is not None and purchased_perishable_grams is not None and number(used_perishable_grams) > number(purchased_perishable_grams):
        raise ValueError('Used purchased grams cannot exceed their purchased amount')
    return ratio(used_perishable_grams, purchased_perishable_grams)


def weights(mode: Mode, custom: Mapping[str, int | Decimal] | None = None):
    result = {key: Decimal(value) for key, value in DEFAULT_WEIGHTS.items()}
    if mode == 'diverse':
        result['variety'] = Decimal(35)
    elif mode == 'efficient':
        result['reuse'] = Decimal(40)
    elif mode == 'quick':
        result['time'] = Decimal(45)
    elif mode != 'balanced':
        raise ValueError('Unsupported planning mode')
    for key, value in (custom or {}).items():
        if key not in METRICS:
            raise ValueError('Unsupported planning metric')
        result[key] = number(value)
    if not any(result.values()):
        raise ValueError('At least one metric weight must be positive')
    return result


@dataclass(frozen=True)
class Ranked:
    id: str
    score: Decimal | None
    included: tuple[str, ...]
    omitted: tuple[str, ...]


def compare(alternatives: Mapping[str, Mapping[str, Decimal | None]], mode: Mode = 'balanced',
            custom: Mapping[str, int | Decimal] | None = None,
            person_minutes: Mapping[str, Decimal | None] | None = None,
            stable_keys: Mapping[str, tuple] | None = None) -> tuple[Ranked, ...]:
    """Use exactly the same known metrics/weights for every alternative."""
    configured = weights(mode, custom)
    if not alternatives:
        return ()
    for metrics in alternatives.values():
        if set(metrics)-set(METRICS):
            raise ValueError('Unsupported planning metric')
        for value in metrics.values():
            if value is not None and number(value) > 100:
                raise ValueError('Metric scores must be at most 100')
    included = tuple(key for key in METRICS if configured[key] and all(metrics.get(key) is not None for metrics in alternatives.values()))
    omitted = tuple(key for key in METRICS if key not in included)
    denominator = sum((configured[key] for key in included), Decimal(0))
    result = []
    with localcontext() as context:
        context.prec = 40
        for id, metrics in alternatives.items():
            value = sum((number(metrics[key])*configured[key] for key in included), Decimal(0))/denominator if denominator else None
            result.append(Ranked(id, value, included, omitted))
    known_times = person_minutes is not None and all(person_minutes.get(id) is not None for id in alternatives)
    if known_times:
        for id in alternatives:
            number(person_minutes[id])
    return tuple(sorted(result, key=lambda row: (
        -(row.score if row.score is not None else Decimal(0)),
        person_minutes[row.id] if known_times else Decimal(0),
        (stable_keys or {}).get(row.id, (row.id,)), row.id)))

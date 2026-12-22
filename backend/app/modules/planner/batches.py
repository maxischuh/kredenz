"""Deterministic chronological serving allocation; no inferred physical consumption."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext
from .safety import instant, positive


@dataclass(frozen=True)
class MealDemand:
    id: str
    at: datetime
    servings: Decimal

    def __post_init__(self):
        if not self.id:
            raise ValueError('A meal identity is required')
        positive(self.servings)
        object.__setattr__(self,'at',instant(self.at))


@dataclass(frozen=True)
class Share:
    meal_id: str
    at: datetime
    servings: Decimal


@dataclass(frozen=True)
class Batch:
    number: int
    servings: Decimal
    shares: tuple[Share, ...]


def allocate(meals: tuple[MealDemand, ...], maximum_servings: Decimal, *, batch_limit=2000) -> tuple[Batch, ...]:
    positive(maximum_servings)
    if isinstance(batch_limit,bool) or not isinstance(batch_limit,int) or not 1 <= batch_limit <= 2000:
        raise ValueError('Batch limit must be an integer from 1 to 2000')
    if len({meal.id for meal in meals}) != len(meals):
        raise ValueError('Meal identities must be unique')
    ordered = sorted(meals,key=lambda row:(row.at,row.id))
    result, shares, used = [], [], Decimal(0)
    values = [maximum_servings,*(meal.servings for meal in meals)]
    whole = max(max(0,len(value.as_tuple().digits)+value.as_tuple().exponent) for value in values)
    fraction = max(max(0,-value.as_tuple().exponent) for value in values)
    with localcontext() as context:
        context.prec = max(40,whole+fraction+len(str(len(meals)+1))+2)
        for meal in ordered:
            left = meal.servings
            while left > 0:
                if len(result) >= batch_limit:
                    raise ValueError('SEARCH_LIMIT')
                take = min(left,maximum_servings-used)
                shares.append(Share(meal.id,meal.at,take))
                left -= take
                used += take
                if used == maximum_servings:
                    result.append(Batch(len(result),used,tuple(shares)))
                    shares,used = [],Decimal(0)
        if shares:
            if len(result) >= batch_limit:
                raise ValueError('SEARCH_LIMIT')
            result.append(Batch(len(result),used,tuple(shares)))
    return tuple(result)


def readiness(dependencies: dict[str, tuple[str, ...]], shares: tuple[Share, ...], ready_by_meal: dict[str,str],
              default_ready: str | None, latest_end: datetime, storage_keys: frozenset[str] = frozenset()):
    """Pin each consumed output, while later portions may have later thaw steps.

    Storage branches without any consumer are optional. Their descendants are
    omitted too; a consumed descendant would retain every ancestor instead.
    """
    latest_end = instant(latest_end)
    deadlines = {key: latest_end for key in dependencies}
    if default_ready is None:
        bound = min((share.at for share in shares),default=latest_end)
        return {key:min(latest_end,bound) for key in dependencies},frozenset(dependencies)
    required = set()
    for share in shares:
        pending, ancestors = [ready_by_meal.get(share.meal_id,default_ready)],set()
        while pending:
            key = pending.pop()
            if key not in dependencies:
                raise ValueError('READINESS_STEP_MISSING')
            if key in ancestors:
                continue
            ancestors.add(key)
            pending.extend(dependencies[key])
        required.update(ancestors)
        for key in ancestors:
            deadlines[key] = min(deadlines[key],share.at)
    removed = set(storage_keys)-required
    changed = True
    while changed:
        extra = {key for key,parents in dependencies.items() if key not in removed and any(parent in removed for parent in parents)}
        changed = bool(extra)
        removed.update(extra)
    return deadlines,frozenset(set(dependencies)-removed)

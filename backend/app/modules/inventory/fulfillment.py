"""Pure actual-meal credit followed by eligible finished-recipe allocation.

Calendar passage is never a consumption event. A closed meal is an explicit
recorded outcome; open events retain unmet demand after recorded consumption.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Mapping

from .allocation import Allocation, Lot, Need, StockKey, Reservation, allocate
from .quantities import InventoryConflict, Quantity, nonnegative, decimal_context


@dataclass(frozen=True)
class MealRequirement:
    event_id: str
    production_id: str
    recipe_version_id: str | None
    servings: Decimal
    consumed_servings: Decimal
    closed: bool
    at: datetime
    consumption_end: datetime | None = None

    def __post_init__(self):
        nonnegative(self.servings)
        nonnegative(self.consumed_servings)
        if not self.event_id or not self.production_id:
            raise InventoryConflict('INVALID_MEAL_EVENT')
        if self.at.tzinfo is None or self.at.utcoffset() is None:
            raise InventoryConflict('TIMEZONE_REQUIRED')
        if self.consumption_end is not None:
            if self.consumption_end.tzinfo is None or self.consumption_end.utcoffset() is None:
                raise InventoryConflict('TIMEZONE_REQUIRED')
            if self.consumption_end <= self.at:
                raise InventoryConflict('INVALID_CONSUMPTION_WINDOW')


@dataclass(frozen=True)
class Fulfillment:
    allocations: tuple[Allocation, ...]
    remaining: Mapping[str,Decimal]
    rejected: Mapping[str, tuple[tuple[str,str], ...]]


@decimal_context
def calculate(meals: tuple[MealRequirement,...], lots: tuple[Lot,...], reservations: tuple[Reservation,...] = ()) -> Fulfillment:
    if len({meal.event_id for meal in meals}) != len(meals):
        raise InventoryConflict('DUPLICATE_MEAL_EVENT')
    needs = []
    remaining = {}
    for meal in meals:
        left = Decimal(0) if meal.closed else max(Decimal(0),meal.servings-meal.consumed_servings)
        remaining[meal.event_id] = left
        if left:
            key = StockKey('recipe',meal.production_id,meal.recipe_version_id or 'manual')
            needs.append(Need(meal.event_id,meal.production_id,key,Quantity(left,'count'),meal.at,
                              meal.consumption_end or meal.at+timedelta(microseconds=1)))
    result = allocate(tuple(needs),lots,reservations)
    for id,quantity in result.remaining.items():
        remaining[id] = quantity.value
    return Fulfillment(result.allocations,remaining,result.rejected)

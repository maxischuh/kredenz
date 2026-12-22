"""Pure inputs for variant metrics; every unknown fact yields None, never a guess.

Nutrition uses only targets whose owners explicitly opted in, and only planned
meals of the compared plan. Time uses reviewed workflow labor against reviewed
cook availability. Variety uses reviewed cuisine labels of dinner productions.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext
from math import ceil
from typing import Mapping, Sequence

from .scoring import PersonDay


@dataclass(frozen=True)
class PlannedMeal:
    local_date: date
    slot: str
    production_id: str
    diners: tuple[tuple[str | None, Decimal], ...]  # (membership_id, portions)


@dataclass(frozen=True)
class Target:
    protein: Decimal | None
    fibre: Decimal | None


def person_days(meals: Sequence[PlannedMeal], selected: Mapping[str, str],
                serving: Mapping[str, Mapping[str, Decimal | None] | None],
                targets: Mapping[str, Target]) -> tuple[PersonDay, ...]:
    """Daily protein/fibre per opted-in member; a manual or unmapped meal makes that day incomplete."""
    days: dict[tuple[str, date], dict] = defaultdict(lambda: {'protein': Decimal(0), 'fibre': Decimal(0), 'protein_ok': True, 'fibre_ok': True})
    with localcontext() as context:
        context.prec = 40
        for meal in meals:
            values = serving.get(selected[meal.production_id])
            for member, portions in meal.diners:
                if member not in targets:
                    continue
                day = days[(member, meal.local_date)]
                for key, metric in (('protein', 'protein_g'), ('fibre', 'fibre_g')):
                    value = None if values is None else values.get(metric)
                    if value is None:
                        day[key + '_ok'] = False
                    else:
                        day[key] += value*portions
    result = []
    for (member, _), day in sorted(days.items(), key=lambda item: (item[0][0], item[0][1])):
        target = targets[member]
        needs_protein, needs_fibre = target.protein is not None, target.fibre is not None
        if not (needs_protein or needs_fibre):
            continue
        complete = (day['protein_ok'] or not needs_protein) and (day['fibre_ok'] or not needs_fibre)
        result.append(PersonDay(day['protein'] if day['protein_ok'] else None, day['fibre'] if day['fibre_ok'] else None,
                                target.protein, target.fibre, complete))
    return tuple(result)


def variety_inputs(meals: Sequence[PlannedMeal], selected: Mapping[str, str],
                   cuisines: Mapping[str, tuple[str, ...] | None]) -> tuple[int, int] | None:
    """Return (distinct reviewed cuisines, dinners), or None when any dinner lacks a reviewed cuisine."""
    dinners = [meal for meal in meals if meal.slot == 'dinner']
    if not dinners:
        return None
    labels = set()
    for meal in dinners:
        known = cuisines.get(selected[meal.production_id])
        if not known:
            return None
        labels.update(label.casefold() for label in known)
    return len(labels), len(dinners)


def active_person_minutes(meals: Sequence[PlannedMeal], selected: Mapping[str, str],
                          workflows: Mapping[str, tuple[Decimal, int] | None]) -> Decimal | None:
    """Sum reviewed workflow labor over the batches each production needs.

    ``workflows`` maps a candidate to ``(batch_servings, labor minutes per batch)``;
    labor is step duration times active cooks. Demand is planned portions before
    stock credit, so a larger batch count is never hidden.
    """
    demand: dict[str, Decimal] = defaultdict(Decimal)
    for meal in meals:
        demand[meal.production_id] += sum((portions for _, portions in meal.diners), Decimal(0))
    total = Decimal(0)
    for production, servings in demand.items():
        facts = workflows.get(selected[production])
        if facts is None:
            return None
        batch_servings, labor = facts
        if servings > 0:
            total += ceil(servings/batch_servings)*labor
    return total


def available_person_minutes(windows: Sequence[Sequence[tuple[datetime, datetime]]], start: datetime, end: datetime) -> Decimal | None:
    """Reviewed cook-window minutes inside [start, end); None without any availability."""
    minutes = Decimal(0)
    for cook in windows:
        for opens, closes in cook:
            overlap = min(closes, end)-max(opens, start)
            if overlap > timedelta(0):
                minutes += Decimal(overlap.total_seconds())/60
    return minutes if minutes > 0 else None


@dataclass(frozen=True)
class ComponentUse:
    """One reviewed component demand of a recipe at its base servings, in the component's output unit."""
    version_id: str
    quantity: Decimal
    output: Decimal
    shared: bool          # explicitly confirmed as combinable across productions
    operations: int       # reviewed workflow steps per batch


@dataclass(frozen=True)
class PerishableUse:
    """One ingredient quantity at the recipe's base servings; grams are required only for perishables."""
    ingredient_id: str
    grams: Decimal | None
    shelf_life_days: int | None   # None means reviewed non-perishable


@dataclass(frozen=True)
class RecipeFacts:
    base_servings: Decimal
    components: tuple[ComponentUse, ...]
    perishables: tuple[PerishableUse, ...]


def servings_by_production(meals: Sequence[PlannedMeal]) -> dict[str, Decimal]:
    result: dict[str, Decimal] = defaultdict(Decimal)
    for meal in meals:
        result[meal.production_id] += sum((portions for _, portions in meal.diners), Decimal(0))
    return result


def reuse_inputs(meals: Sequence[PlannedMeal], selected: Mapping[str, str],
                 recipes: Mapping[str, RecipeFacts | None]) -> tuple[int, int] | None:
    """(saved, baseline) preparation operations of whole reviewed component batches.

    Baseline cooks every production's component demand separately. Only
    components explicitly confirmed for reuse combine demand across productions.
    Any recipe without complete reviewed component facts makes the result unknown.
    Manual meals contribute no component claim.
    """
    servings = servings_by_production(meals)
    demand: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    used: dict[str, ComponentUse] = {}
    with localcontext() as context:
        context.prec = 40
        for production, count in servings.items():
            choice = selected[production]
            if choice.startswith('manual:'):
                continue
            facts = recipes.get(choice)
            if facts is None:
                return None
            for use in facts.components:
                demand[use.version_id][production] += use.quantity*count/facts.base_servings
                used[use.version_id] = use
        baseline = saved = 0
        for version, by_production in demand.items():
            use = used[version]
            separate = sum(ceil(amount/use.output) for amount in by_production.values())
            combined = ceil(sum(by_production.values(), Decimal(0))/use.output) if use.shared else separate
            baseline += separate*use.operations
            saved += (separate-combined)*use.operations
    return (saved, baseline) if baseline else None


def waste_inputs(meals: Sequence[PlannedMeal], selected: Mapping[str, str],
                 recipes: Mapping[str, RecipeFacts | None]) -> tuple[Decimal, Decimal] | None:
    """(used in time, purchased) perishable grams for one purchase at each ingredient's first planned use.

    Planned demand only: stock on hand and package rounding are not modelled.
    A perishable use counts as in time while it falls within the reviewed shelf
    life counted in local days from that first use. Unknown recipes, unreviewed
    ingredients or unconvertible perishable quantities make the result unknown.
    """
    uses: dict[str, list[tuple[date, Decimal]]] = defaultdict(list)
    shelf: dict[str, int] = {}
    with localcontext() as context:
        context.prec = 40
        for meal in meals:
            choice = selected[meal.production_id]
            if choice.startswith('manual:'):
                return None
            facts = recipes.get(choice)
            if facts is None:
                return None
            count = sum((portions for _, portions in meal.diners), Decimal(0))
            for use in facts.perishables:
                if use.shelf_life_days is None:
                    continue
                if use.grams is None:
                    return None
                shelf[use.ingredient_id] = use.shelf_life_days
                uses[use.ingredient_id].append((meal.local_date, use.grams*count/facts.base_servings))
        purchased = used = Decimal(0)
        for ingredient, rows in uses.items():
            first = min(day for day, _ in rows)
            for day, grams in rows:
                purchased += grams
                if (day-first).days < shelf[ingredient]:
                    used += grams
    return (used, purchased) if purchased else None

"""Decimal nutrition arithmetic with explicit per-metric coverage and source bases."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext
from typing import Mapping

METRICS=('kcal','protein_g','fibre_g','carbs_g','fat_g')
PROTEIN_THRESHOLDS=((Decimal('1'),'very_high'),(Decimal('.8'),'high'),(Decimal('.65'),'good'),(Decimal('.5'),'moderate'),(Decimal('0'),'low'))


class NutritionConflict(ValueError):
    def __init__(self,code):
        super().__init__(code)
        self.code=code


def nonnegative(value:Decimal|None):
    if value is not None and (not value.is_finite() or value<0):
        raise NutritionConflict('INVALID_NUTRIENT')


@dataclass(frozen=True)
class Profile:
    values:Mapping[str,Decimal|None]
    basis_g:Decimal=Decimal(100)
    source:str='custom'
    source_version:str='synthetic'

    def __post_init__(self):
        if not self.basis_g.is_finite() or self.basis_g<=0:
            raise NutritionConflict('INVALID_NUTRIENT_BASIS')
        if set(self.values)-set(METRICS):
            raise NutritionConflict('INVALID_NUTRIENT')
        for value in self.values.values():nonnegative(value)


@dataclass(frozen=True)
class Input:
    id:str
    edible_g:Decimal|None
    profile:Profile|None
    confirmed:bool=True

    def __post_init__(self):
        nonnegative(self.edible_g)


@dataclass(frozen=True)
class Coverage:
    known_inputs:int
    total_inputs:int
    known_edible_g:Decimal
    total_edible_g:Decimal|None
    complete:bool


@dataclass(frozen=True)
class Metric:
    value:Decimal|None
    known_value:Decimal
    coverage:Coverage


def calculate(inputs,actual_yield:Decimal)->dict[str,Metric]:
    if not actual_yield.is_finite() or actual_yield<=0:
        raise NutritionConflict('INVALID_SERVINGS')
    items=list(inputs)
    if len({item.id for item in items})!=len(items):
        raise NutritionConflict('DUPLICATE_NUTRITION_INPUT')
    relevant=[item for item in items if item.edible_g is None or item.edible_g>0 or not item.confirmed]
    result={}
    with localcontext() as context:
        context.prec=40
        mass=None if any(item.edible_g is None or not item.confirmed for item in relevant) else sum((item.edible_g for item in relevant),Decimal(0))
        for metric in METRICS:
            known=[item for item in relevant if item.confirmed and item.edible_g is not None and item.profile is not None and item.profile.values.get(metric) is not None]
            subtotal=sum((item.edible_g*item.profile.values[metric]/item.profile.basis_g for item in known),Decimal(0))
            complete=bool(relevant) and len(known)==len(relevant)
            coverage=Coverage(len(known),len(relevant),sum((item.edible_g for item in known),Decimal(0)),mass,complete)
            result[metric]=Metric(subtotal/actual_yield if complete else None,subtotal/actual_yield,coverage)
    return result


def score(kcal:Decimal|None,grams:Decimal|None,multiplier:Decimal)->Decimal|None:
    nonnegative(grams)
    if kcal is not None and not kcal.is_finite():raise NutritionConflict('INVALID_NUTRIENT')
    if kcal is None or kcal<=0 or grams is None:return None
    if multiplier<=0 or not multiplier.is_finite():raise NutritionConflict('INVALID_NUTRIENT_BASIS')
    with localcontext() as context:
        context.prec=40
        return multiplier*grams/kcal


def protein_score(kcal,grams):return score(kcal,grams,Decimal(10))
def fibre_score(kcal,grams):return score(kcal,grams,Decimal(100))


def protein_band(value:Decimal|None,thresholds=PROTEIN_THRESHOLDS)->str|None:
    nonnegative(value)
    if value is None:return None
    return next(label for threshold,label in thresholds if value>=threshold)


def display_score(value:Decimal|None)->str|None:
    nonnegative(value)
    if value is None:return None
    with localcontext() as context:
        context.prec=max(40,len(value.as_tuple().digits)+abs(value.as_tuple().exponent)+4)
        return format(value.quantize(Decimal('.01'),rounding=ROUND_HALF_UP),'f')


def rounding_crosses_threshold(value:Decimal|None,thresholds=PROTEIN_THRESHOLDS)->bool:
    return value is not None and protein_band(value,thresholds)!=protein_band(Decimal(display_score(value)),thresholds)


def intake(per_serving:Mapping[str,Decimal|None],portions:Decimal)->dict[str,Decimal|None]:
    if not portions.is_finite() or portions<=0:raise NutritionConflict('INVALID_PORTIONS')
    for value in per_serving.values():nonnegative(value)
    with localcontext() as context:
        context.prec=40
        return {key:value*portions if value is not None else None for key,value in per_serving.items()}


def total_intake(meals)->dict[str,Decimal|None]:
    items=list(meals)
    with localcontext() as context:
        context.prec=40
        totals={}
        for metric in METRICS:
            values=[item.get(metric) for item in items]
            for value in values:nonnegative(value)
            totals[metric]=sum(values,Decimal(0)) if values and all(value is not None for value in values) else None
        return totals

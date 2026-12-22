"""Pure meal demand; production is counted once independently of consumption dates."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Iterable, Mapping


class DemandConflict(ValueError):
    def __init__(self,code,**params):
        super().__init__(code)
        self.code,self.params=code,params


@dataclass(frozen=True)
class Diner:
    membership_id: str | None = None
    guest_key: str | None = None
    portions: Decimal = Decimal('1')

    def __post_init__(self):
        if bool(self.membership_id)==bool(self.guest_key):
            raise DemandConflict('INVALID_DINER')
        if not self.portions.is_finite() or self.portions<=0:
            raise DemandConflict('INVALID_PORTIONS')

    @property
    def identity(self):
        return ('member',self.membership_id) if self.membership_id else ('guest',self.guest_key)


@dataclass(frozen=True)
class Meal:
    local_date: date
    slot: str
    production_key: str
    recipe_version_id: str
    diners: tuple[Diner,...]

    def __post_init__(self):
        if len({diner.identity for diner in self.diners})!=len(self.diners):
            raise DemandConflict('DUPLICATE_DINER')


@dataclass(frozen=True)
class ProductionDemand:
    production_key: str
    recipe_version_id: str
    servings: Decimal
    scale_factor: Decimal | None
    voter_ids: frozenset[str]


def meal_servings(meal:Meal)->Decimal:
    return sum((diner.portions for diner in meal.diners),Decimal(0))


def daily_demand(meals:Iterable[Meal])->dict[date,Decimal]:
    days={}
    for meal in meals:
        days[meal.local_date]=days.get(meal.local_date,Decimal(0))+meal_servings(meal)
    return days


def personal_demand(meals:Iterable[Meal])->dict[tuple[str,str],Decimal]:
    totals={}
    for meal in meals:
        for diner in meal.diners:
            totals[diner.identity]=totals.get(diner.identity,Decimal(0))+diner.portions
    return totals


def weekly_demand(meals:Iterable[Meal],week_start:date)->Decimal:
    if week_start.weekday()!=0:
        raise DemandConflict('INVALID_WEEK_START')
    return sum((meal_servings(meal) for meal in meals if 0<=(meal.local_date-week_start).days<7),Decimal(0))


def production_demand(meals:Iterable[Meal],base_servings:Mapping[str,Decimal|None],eligible_voter_ids:Iterable[str]=())->list[ProductionDemand]:
    grouped={}
    eligible=set(eligible_voter_ids)
    for meal in meals:
        existing=grouped.setdefault(meal.production_key,[])
        if existing and existing[0].recipe_version_id!=meal.recipe_version_id:
            raise DemandConflict('PRODUCTION_RECIPE_CONFLICT',production_key=meal.production_key)
        existing.append(meal)
    result=[]
    for key,entries in sorted(grouped.items()):
        amount=sum((meal_servings(meal) for meal in entries),Decimal(0))
        if amount==0:
            continue
        version=entries[0].recipe_version_id
        base=base_servings.get(version)
        if base is not None and (not base.is_finite() or base<=0):
            raise DemandConflict('INVALID_SERVINGS')
        # Preserve internal precision; quantities are never rounded through binary floats.
        with localcontext() as context:
            context.prec=40
            scale=amount/base if base is not None else None
        voters=frozenset(diner.membership_id for meal in entries for diner in meal.diners if diner.membership_id in eligible)
        result.append(ProductionDemand(key,version,amount,scale,voters))
    return result

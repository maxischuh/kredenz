from datetime import date
from decimal import Decimal
import pytest
from app.modules.plans.demand import Diner,Meal,DemandConflict,daily_demand,meal_servings,personal_demand,production_demand,weekly_demand

MONDAY=date(2027,1,4)
SUNDAY=date(2027,1,3)


def meal(day,slot,key,*diners,version='recipe-version'):
    return Meal(day,slot,key,version,tuple(diners))


def test_contract_demand_counts_person_once_as_voter_and_keeps_guest_portions():
    meals=[meal(MONDAY,'dinner','mon',Diner('a'),Diner(guest_key='visitor-1',portions=Decimal('.5'))),
           meal(date(2027,1,5),'lunch','mon',Diner('a'))]
    result=production_demand(meals,{'recipe-version':Decimal('4')},['a','b'])[0]
    assert result.servings==Decimal('2.5')
    assert result.scale_factor==Decimal('0.625')
    assert result.voter_ids==frozenset({'a'})
    assert daily_demand(meals)=={MONDAY:Decimal('1.5'),date(2027,1,5):Decimal('1')}
    assert personal_demand(meals)=={('member','a'):Decimal('2'),('guest','visitor-1'):Decimal('.5')}
    assert weekly_demand(meals,MONDAY)==Decimal('2.5')


def test_sunday_dinner_monday_lunch_uses_one_production_across_weeks():
    meals=[meal(SUNDAY,'dinner','carry',Diner('a'),Diner('b')),
           meal(MONDAY,'lunch','carry',Diner('a'))]
    produced=production_demand(meals,{'recipe-version':Decimal('4')})
    assert len(produced)==1 and produced[0].servings==3
    assert produced[0].scale_factor==Decimal('.75')
    assert weekly_demand(meals,date(2026,12,28))==2
    assert weekly_demand(meals,MONDAY)==1


def test_variable_people_attendance_and_zero_demand():
    dinner=meal(MONDAY,'dinner','batch',*(Diner(str(index)) for index in range(5)))
    lunch=meal(MONDAY,'lunch','batch',Diner('a',portions=Decimal('1.0001')))
    skipped=meal(MONDAY,'breakfast','skip')
    result=production_demand([dinner,lunch,skipped],{'recipe-version':Decimal('2')},['a','not-eating'])
    assert len(result)==1 and result[0].servings==Decimal('6.0001')
    assert result[0].voter_ids==frozenset({'a'})
    assert meal_servings(skipped)==0
    assert production_demand([lunch],{})[0].scale_factor is None


@pytest.mark.parametrize('diners',[(Diner('a'),Diner('a')),(Diner(guest_key='guest'),Diner(guest_key='guest'))])
def test_duplicate_diner_in_one_meal_is_invalid(diners):
    with pytest.raises(DemandConflict,match='DUPLICATE_DINER'):
        Meal(MONDAY,'lunch','p','recipe',diners)


def test_conflicting_versions_and_invalid_portions_fail_explicitly():
    with pytest.raises(DemandConflict,match='PRODUCTION_RECIPE_CONFLICT'):
        production_demand([meal(MONDAY,'dinner','p',Diner('a'),version='one'),meal(MONDAY,'lunch','p',Diner('b'),version='two')],{})
    for number in ['0','-1','NaN','Infinity']:
        with pytest.raises(DemandConflict,match='INVALID_PORTIONS'):
            Diner('a',portions=Decimal(number))
    for values in [{},{'membership_id':'a','guest_key':'g'}]:
        with pytest.raises(DemandConflict,match='INVALID_DINER'):
            Diner(**values)

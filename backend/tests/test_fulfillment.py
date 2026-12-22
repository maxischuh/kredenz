"""Actual outcomes and remaining cooked servings cannot credit an event twice."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from decimal import Decimal as D
import pytest
from app.modules.inventory.allocation import Lot,StockKey
from app.modules.inventory.quantities import Quantity,InventoryConflict
from app.modules.inventory.fulfillment import MealRequirement,calculate

BASE = datetime(2027,1,4,12,tzinfo=timezone.utc)


def meals():
    return (MealRequirement('dinner','production','version',D(2),D(0),False,BASE),
            MealRequirement('lunch','production','version',D(1),D(0),False,BASE+timedelta(days=1)))


def lot(quantity=3):
    return Lot('cooked',StockKey('recipe','production','version'),Quantity(D(quantity),'count'),BASE-timedelta(hours=1),
               BASE+timedelta(days=2),'exclusive',True)


def test_finished_servings_fund_meals_before_any_new_raw_production():
    result = calculate(meals(),(lot(),))
    assert result.remaining == {'dinner':0,'lunch':0}
    assert [(row.need_id,row.assigned.value) for row in result.allocations] == [('dinner',D(2)),('lunch',D(1))]


def test_recorded_consumption_and_remaining_stock_each_count_exactly_once():
    after = (replace(meals()[0],consumed_servings=D(2),closed=True),meals()[1])
    result = calculate(after,(lot(1),))
    assert result.remaining == {'dinner':0,'lunch':0}
    assert [(row.need_id,row.assigned.value) for row in result.allocations] == [('lunch',D(1))]
    # Meal events survive plan clones; duplicate snapshots cannot both consume credit.
    with pytest.raises(InventoryConflict,match='DUPLICATE_MEAL_EVENT'):
        calculate((after[0],after[0]),(lot(1),))


def test_low_actual_yield_and_expired_remaining_food_leave_real_unmet_demand():
    result = calculate(meals(),(lot(2),))
    assert result.remaining == {'dinner':0,'lunch':1}
    consumed = (replace(meals()[0],consumed_servings=D(2),closed=True),meals()[1])
    assert calculate(consumed,()).remaining == {'dinner':0,'lunch':1}
    expired = replace(lot(),use_by=meals()[1].at)
    result = calculate(meals(),(expired,))
    assert result.remaining['lunch'] == 1 and result.rejected['lunch'][0][1] == 'LOT_EXPIRES_BEFORE_CONSUMPTION'


def test_an_explicitly_closed_or_skipped_event_never_becomes_an_automatic_recook():
    closed = replace(meals()[0],consumed_servings=D('0.625'),closed=True)
    assert calculate((closed,),()).remaining == {'dinner':0}
    skipped = replace(closed,consumed_servings=D(0))
    assert calculate((skipped,),()).remaining == {'dinner':0}
    opened = replace(closed,closed=False)
    assert calculate((opened,),()).remaining == {'dinner':D('1.375')}

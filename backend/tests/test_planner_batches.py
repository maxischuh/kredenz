"""Production batches retain variable per-event demand and chronological uses."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
import pytest
from app.modules.planner.batches import MealDemand, allocate

MONDAY = datetime(2027,1,4,12,tzinfo=timezone.utc)


def test_600_and_400_share_one_reviewed_1000_batch_with_original_preparation():
    meals = (MealDemand('dinner',MONDAY,D(600)),MealDemand('lunch',MONDAY+timedelta(days=1),D(400)))
    result = allocate(meals,D(1000))
    assert len(result) == 1 and result[0].servings == 1000
    assert [(row.meal_id,row.servings) for row in result[0].shares] == [('dinner',D(600)),('lunch',D(400))]
    assert allocate(meals[::-1],D(1000)) == result


def test_guest_changes_and_fractional_demand_fill_only_required_batches():
    meals = (MealDemand('dinner',MONDAY,D('3.25')),MealDemand('lunch',MONDAY+timedelta(days=1),D('0.5')))
    result = allocate(meals,D('1.5'))
    assert [row.servings for row in result] == [D('1.5'),D('1.5'),D('0.75')]
    assert [(row.meal_id,row.servings) for row in result[-1].shares] == [('dinner',D('0.25')),('lunch',D('0.5'))]
    smaller = allocate((MealDemand('dinner',MONDAY,D('0.625')),),D('1.5'))
    assert smaller[0].servings == D('0.625') and len(smaller) == 1


def test_missing_or_unbounded_batch_inputs_are_not_silently_truncated():
    assert allocate((),D(1)) == ()
    with pytest.raises(ValueError,match='SEARCH_LIMIT'):
        allocate((MealDemand('many',MONDAY,D(3)),),D(1),batch_limit=2)
    with pytest.raises(ValueError):
        allocate((MealDemand('same',MONDAY,D(1)),MealDemand('same',MONDAY,D(1))),D(1))
    for value in (D(0),D(-1),D('NaN'),D('Infinity')):
        with pytest.raises(ValueError):
            allocate((),value)


def test_fresh_dinner_does_not_wait_for_next_day_thaw_and_fresh_only_batch_skips_storage():
    from app.modules.planner.batches import readiness
    meals = (MealDemand('dinner',MONDAY,D(600)),MealDemand('lunch',MONDAY+timedelta(days=1),D(400)))
    batch = allocate(meals,D(1000))[0]
    dependencies = {'prepare':(),'plate':('prepare',),'cool':('plate',),'freeze':('cool',),'thaw':('freeze',)}
    end = MONDAY+timedelta(days=2)
    deadlines, selected = readiness(dependencies,batch.shares,{'lunch':'thaw'},'plate',end,frozenset(('cool','freeze','thaw')))
    assert selected == frozenset(dependencies)
    assert deadlines['prepare'] == deadlines['plate'] == MONDAY
    assert deadlines['cool'] == deadlines['freeze'] == deadlines['thaw'] == meals[1].at
    fresh = allocate((meals[0],),D(1000))[0]
    deadlines, selected = readiness(dependencies,fresh.shares,{},'plate',end,frozenset(('cool','freeze','thaw')))
    assert selected == frozenset(('prepare','plate'))
    with pytest.raises(ValueError,match='READINESS_STEP_MISSING'):
        readiness(dependencies,batch.shares,{'lunch':'absent'},'plate',end)

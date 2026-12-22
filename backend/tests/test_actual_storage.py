"""Exact physical occupancy survives calendar passage and shares planned space."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from decimal import Decimal as D
from fractions import Fraction
import pytest
from app.modules.planner.actual_storage import PhysicalOutput,PlannedUse,project
from app.modules.planner.safety import Storage,Hold,validate

NOW = datetime(2027,1,4,12,tzinfo=timezone.utc)
END = NOW+timedelta(hours=3)


def output(**fields):
    return replace(PhysicalOutput('cooked',D(3),'available','cold',D(900),'ml','chilled',NOW-timedelta(hours=1),D(3),
        reviewed=True,rule_source='Synthetic reviewed physical container'),**fields)


def test_fixed_container_space_remains_until_last_real_or_planned_portion():
    uses = (PlannedUse('dinner','cooked',NOW+timedelta(hours=1),D(2)),PlannedUse('lunch','cooked',NOW+timedelta(hours=2),D(1)))
    result = project((output(),),uses,now=NOW,start=NOW,end=END)
    assert not result.conflicts
    assert [row.quantity for row in result.holds] == [900,900]
    assert result.holds[-1].end == uses[-1].at+timedelta(microseconds=1)
    assert output().remaining == 3  # Projection never executes consumption.


def test_explicit_linear_remaining_uses_exact_reviewed_space_ratio():
    row = output(space_quantity=D(1),quantity_mode='linear_remaining')
    uses = (PlannedUse('first','cooked',NOW+timedelta(hours=1),D(1)),PlannedUse('second','cooked',NOW+timedelta(hours=2),D(1)))
    result = project((row,),uses,now=NOW,start=NOW,end=END)
    assert not result.conflicts
    assert [hold.quantity for hold in result.holds] == [Fraction(1),Fraction(2,3),Fraction(1,3)]
    changed = replace(row,remaining=D(2))  # Actual prior disposal/use already changed physical quantity.
    result = project((changed,),(),now=NOW,start=NOW,end=END)
    assert result.holds[0].quantity == Fraction(2,3)


def test_past_calendar_use_does_not_free_unrecorded_physical_stock():
    use = PlannedUse('overdue','cooked',NOW-timedelta(minutes=1),D(3))
    result = project((output(),),(use,),now=NOW,start=NOW,end=END)
    assert result.holds[-1].end == END and result.holds[0].quantity == 900
    assert result.conflicts[0].reason == 'ACTUAL_USE_OVERDUE'
    quarantined = project((output(status='quarantined'),),(),now=NOW,start=NOW,end=END)
    assert quarantined.holds[0].quantity == 900  # Unsafe food still occupies physical space.
    assert not project((output(remaining=D(0),status='discarded'),),(),now=NOW,start=NOW,end=END).holds


def test_tracked_actual_food_and_planned_output_share_capacity():
    actual = project((output(),),(),now=NOW,start=NOW,end=END)
    room = Storage('cold',D(1000),'ml',True,('chilled',),True,'Synthetic reviewed thermal capability')
    planned = Hold('new','cold',D(101),'ml',NOW,END,'chilled')
    assert any(row.reason == 'STORAGE_CAPACITY' for row in validate((),(),(room,),(*actual.holds,planned)))
    assert not validate((),(),(room,),(*actual.holds,replace(planned,quantity=D(100))))


def test_missing_review_recount_and_work_limits_never_certify_occupancy():
    assert project((output(reviewed=False),),(),now=NOW,start=NOW,end=END).conflicts[0].reason == 'ACTUAL_STORAGE_UNREVIEWED'
    assert project((output(quantity_mode='linear_remaining',remaining=D(4)),),(),now=NOW,start=NOW,end=END).conflicts[0].reason == 'ACTUAL_STORAGE_RECOUNT_REVIEW'
    assert project((output(),),(PlannedUse('a','cooked',NOW,D(1)),),now=NOW,start=NOW,end=END,limit=1).conflicts[0].code == 'SEARCH_LIMIT'
    with pytest.raises(ValueError):
        project((output(),output()),(),now=NOW,start=NOW,end=END)


def test_component_use_by_ready_endpoint_frees_input_space_at_that_boundary():
    use = PlannedUse('incorporated','cooked',NOW+timedelta(hours=1),D(3),'end')
    result = project((output(),),(use,),now=NOW,start=NOW,end=END)
    assert not result.conflicts and result.holds[-1].end == use.at
    room = Storage('cold',D(900),'ml',True,('chilled',),True,'Synthetic reviewed cold location')
    new = Hold('finished','cold',D(900),'ml',use.at,END,'chilled')
    assert not validate((),(),(room,),(*result.holds,new))

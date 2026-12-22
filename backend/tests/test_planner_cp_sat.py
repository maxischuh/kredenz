"""Optional established solver compared against the independent small reference."""
from dataclasses import replace
from itertools import product
import pytest

pytest.importorskip('ortools')
from app.modules.planner import cp_sat
from app.modules.planner.schedule import Booking, Cook, Resource, ResourceUse, Step, Window, schedule


def step(id, duration, *, predecessors=(), resources=(), cooks=1, start=0, end=120):
    return Step(id, 'synthetic', duration, predecessors, tuple(ResourceUse(id, units) for id, units in resources), cooks, start, end)


def test_40_elapsed_30_person_minutes_with_shared_combination_equipment():
    steps = (step('chop',10), step('bake',25,predecessors=('chop',),resources=(('combination',1),),cooks=0),
             step('dressing',5,predecessors=('chop',)),step('snack',10,predecessors=('dressing',)),
             step('plate',5,predecessors=('bake','snack')))
    resources, cooks = (Resource('combination',1),), (Cook('cook',(Window(0,120),)),)
    result = cp_sat.schedule(steps,resources,cooks)
    reference = schedule(steps,resources,cooks)
    assert result.status == 'OPTIMAL' and result.schedule.search_complete
    assert result.schedule.person_minutes == reference.person_minutes == 30
    assert result.schedule.elapsed_minutes == reference.elapsed_minutes == 40
    assert cp_sat.schedule(steps[::-1],resources,cooks) == result


def test_small_exhaustive_duration_capacity_cases_agree_on_feasibility_and_labor():
    for first, second, capacity, deadline in product((1,2), (1,3), (1,2), (2,4)):
        steps = (step('a',first,resources=(('hob',1),),end=deadline),
                 step('b',second,resources=(('hob',1),),end=deadline))
        resources = (Resource('hob',capacity),)
        cooks = (Cook('early',(Window(0,deadline),)),Cook('other',(Window(0,deadline),)))
        reference = schedule(steps,resources,cooks)
        result = cp_sat.schedule(steps,resources,cooks)
        assert bool(result.schedule.conflicts) == bool(reference.conflicts), (first,second,capacity,deadline)
        if not reference.conflicts:
            assert result.status == 'OPTIMAL'
            assert result.schedule.person_minutes == reference.person_minutes
            assert result.schedule.elapsed_minutes <= reference.elapsed_minutes


def test_known_bookings_individual_windows_and_half_open_boundaries():
    resources = (Resource('combination',1,(Window(0,35),)),)
    cooks = (Cook('cook',(Window(10,35),)),)
    steps = (step('reheat',5,resources=(('combination',1),),end=35),)
    kwargs = dict(bookings=(Booking('combination',0,10),),cook_bookings=(Booking('cook',10,20),))
    result = cp_sat.schedule(steps,resources,cooks,**kwargs)
    assert result.status == 'OPTIMAL' and result.schedule.person_minutes == 5
    assert 20 <= result.schedule.placements[0].start <= 30
    assert result.schedule.placements[0].cook_ids == ('cook',)
    # The optimizer may shift an isolated step, but cannot leave reviewed windows.
    impossible = cp_sat.schedule((replace(steps[0],latest_end=20),),resources,cooks,**kwargs)
    assert impossible.status == 'INFEASIBLE' and not impossible.schedule.placements


def test_cooks_are_not_anonymous_capacity_and_empty_calendar_is_infeasible():
    steps = (step('a',10,end=10),step('b',10,end=10))
    cooks = (Cook('available',(Window(0,10),)),Cook('absent',()))
    result = cp_sat.schedule(steps,(),cooks)
    assert result.status == 'INFEASIBLE' and result.schedule.search_complete
    assert result.schedule.conflicts[0].code == 'TIME_WINDOW'


def test_structural_errors_and_time_limits_never_return_partial_success():
    for steps in [(step('a',1,predecessors=('a',)),), (step('a',1,resources=(('unknown',1),)),)]:
        result = cp_sat.schedule(steps,(),(Cook('cook',(Window(0,120),)),))
        assert result.status == 'INVALID_INPUT' and result.schedule.conflicts
    limited = cp_sat.schedule(tuple(step(str(i),1,cooks=0) for i in range(100)),(),(),time_limit_seconds=0.000001)
    assert limited.status == 'UNKNOWN' and not limited.schedule.search_complete
    assert not limited.schedule.placements and limited.schedule.conflicts[0].code == 'SEARCH_LIMIT'
    for invalid in [True,0,-1,61,float('inf'),float('nan')]:
        with pytest.raises(ValueError):
            cp_sat.schedule((),(),(),time_limit_seconds=invalid)



def test_model_construction_is_bounded_before_optional_intervals_are_materialized():
    cooks = tuple(Cook('cook-'+str(i),(Window(0,120),)) for i in range(1000))
    result = cp_sat.schedule(tuple(step(str(i),1) for i in range(100)),(),cooks)
    assert result.status == 'MODEL_LIMIT' and not result.schedule.search_complete
    assert result.schedule.conflicts[0].reason == 'CP_SAT_MODEL_SIZE' and not result.schedule.placements


def test_domain_validator_rejects_unsafe_storage_assignment_and_solver_searches_again():
    from app.modules.planner.schedule import ScheduleConflict
    steps = (step('a',1,cooks=0,end=5),)

    def check(rows):
        return (ScheduleConflict('EQUIPMENT','a','cold','STORAGE_CAPACITY'),) if rows[0].start < 3 else ()

    result = cp_sat.schedule(steps,(),(),validate=check)
    assert result.status == 'OPTIMAL' and result.schedule.placements[0].start >= 3
    assert not result.schedule.conflicts

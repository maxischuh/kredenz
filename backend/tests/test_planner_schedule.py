"""Synthetic half-open resource and labor acceptance references."""
import pytest
from app.modules.planner.schedule import Booking, Cook, Resource, ResourceUse, Step, Window, schedule


def step(id, duration, *, predecessors=(), resources=(), cooks=1, start=0, end=120):
    return Step(id, 'production', duration, predecessors, tuple(ResourceUse(id, units) for id, units in resources), cooks, start, end)


def cook(id='cook', start=0, end=120):
    return Cook(id, (Window(start, end),))


def test_reference_has_40_elapsed_and_30_person_minutes():
    steps = (step('chop', 10),
             step('bake', 25, predecessors=('chop',), resources=(('combination', 1),), cooks=0),
             step('dressing', 5, predecessors=('chop',)),
             step('snack', 10, predecessors=('dressing',)),
             step('plate', 5, predecessors=('bake', 'snack')))
    result = schedule(steps, (Resource('combination', 1),), (cook(),))
    assert not result.conflicts and result.search_complete
    assert (result.elapsed_minutes, result.person_minutes) == (40, 30)
    assert [(row.step_id, row.start, row.end) for row in result.placements] == [
        ('chop', 0, 10), ('dressing', 10, 15), ('bake', 10, 35), ('snack', 15, 25), ('plate', 35, 40)]
    assert schedule(steps[::-1], (Resource('combination', 1),), (cook(),)) == result


def test_combination_modes_share_identity_and_half_open_handoff():
    result = schedule((step('reheat', 5, resources=(('combination', 1),), cooks=0, start=10),),
                      (Resource('combination', 1),), (), bookings=(Booking('combination', 10, 35),))
    assert result.placements[0].start == 35
    assert result.person_minutes == 0


def test_four_burners_allow_four_pots_and_reschedule_fifth():
    result = schedule(tuple(step(str(i), 10, resources=(('hob', 1),), cooks=0) for i in range(5)),
                      (Resource('hob', 4),), ())
    assert not result.conflicts
    assert [row.start for row in result.placements] == [0, 0, 0, 0, 10]


def test_cook_windows_are_independent_and_person_minutes_count_every_cook():
    steps = (step('a', 10, cooks=2), step('b', 10, cooks=1))
    result = schedule(steps, (), (cook('early', 0, 10), cook('late', 0, 30)))
    assert [(row.start, row.cook_ids) for row in result.placements] == [(0, ('early', 'late')), (10, ('late',))]
    assert result.person_minutes == 30
    assert schedule((step('manual', 5),), (), ()).conflicts[0].reason == 'COOK_CAPACITY'


def test_backtracking_changes_greedy_order_to_save_tight_window():
    # The long remaining path wins initial priority but blocks a tight-window job.
    result = schedule((step('long', 20, end=40), step('tail', 1, predecessors=('long',), cooks=0, end=40),
                       step('urgent', 5, end=5)), (), (cook(),))
    assert not result.conflicts and result.attempts > 6
    assert [(row.step_id, row.start, row.end) for row in result.placements] == [
        ('urgent', 0, 5), ('long', 5, 25), ('tail', 25, 26)]


def test_backtracking_assigns_the_only_suitable_cook_to_later_dependency():
    result = schedule((step('a', 10), step('b', 20, end=20)), (), (cook('short', 0, 10), cook('long', 0, 30)))
    assert not result.conflicts
    assert {row.step_id: row.cook_ids for row in result.placements} == {'a': ('short',), 'b': ('long',)}


@pytest.mark.parametrize('steps,resources,cooks,code', [
    ((step('a', 1, predecessors=('b',)), step('b', 1, predecessors=('a',))), (), (cook(),), 'CYCLE'),
    ((step('a', 1, predecessors=('missing',)),), (), (cook(),), 'DEPENDENCY_MISSING'),
    ((step('a', 10, end=5),), (), (cook(),), 'TIME_WINDOW'),
    ((step('a', 5, resources=(('oven', 2),)),), (Resource('oven', 1),), (cook(),), 'EQUIPMENT'),
    ((step('a', 5, resources=(('unknown', 1),)),), (), (cook(),), 'NEEDS_REVIEW'),
    ((step('a', 5, end=5),), (), (cook(start=10),), 'TIME_WINDOW'),
    ((step('a', 5, resources=(('oven', 1),), cooks=0, end=10),), (Resource('oven', 1, (Window(20, 40),)),), (), 'TIME_WINDOW'),
])
def test_conflicts_never_return_partial_schedule(steps, resources, cooks, code):
    result = schedule(steps, resources, cooks)
    assert code in {row.code for row in result.conflicts}
    assert result.placements == () and result.elapsed_minutes is None and result.person_minutes is None


def test_existing_double_bookings_are_actionable_and_not_rescheduled():
    for kwargs in [dict(bookings=(Booking('oven', 0, 10), Booking('oven', 5, 15))),
                   dict(cook_bookings=(Booking('cook', 0, 10), Booking('cook', 5, 15)))]:
        result = schedule((step('a', 1),), (Resource('oven', 1),), (cook(),), **kwargs)
        assert result.conflicts[0].code == 'BOOKING_CONFLICT'
    result = schedule((step('a', 5),), (), (cook(),), cook_bookings=(Booking('cook', 0, 10),))
    assert result.placements[0].start == 10


def test_resource_windows_are_enforced_and_capacity_changes_at_boundaries():
    result = schedule((step('a', 10, resources=(('hob', 2),), cooks=0),),
                      (Resource('hob', 3, (Window(5, 30),)),), (),
                      bookings=(Booking('hob', 5, 10, 2), Booking('hob', 10, 20, 1)))
    assert result.placements[0].start == 10


def test_bounded_search_has_no_unsafe_partial_result_and_empty_schedule_is_valid():
    result = schedule((step('a', 5),), (), (cook(),), search_limit=1)
    assert not result.search_complete and result.attempts == 1
    assert result.placements == () and result.conflicts[0].code == 'SEARCH_LIMIT'
    assert schedule((), (), ()).person_minutes == 0
    for limit in [True, 0, -1, 100001]:
        with pytest.raises(ValueError):
            schedule((), (), (), search_limit=limit)


def test_invalid_identity_and_zero_duration_resource_claims_are_rejected():
    with pytest.raises(ValueError):
        schedule((step('a', 1), step('a', 2)), (), (cook(),))
    with pytest.raises(ValueError):
        step('milestone', 0)
    result = schedule((step('milestone', 0, cooks=0),), (), ())
    assert result.elapsed_minutes == 0


def test_storage_validator_can_reject_first_equipment_order_and_find_later_safe_window():
    from app.modules.planner.schedule import ScheduleConflict
    steps = (step('early',10,end=20),step('flexible',10,end=60))

    def check(rows):
        chosen = next(row for row in rows if row.step_id == 'flexible')
        # Synthetic cold space remains occupied through minute 30.
        return (ScheduleConflict('EQUIPMENT','flexible','cold','STORAGE_CAPACITY'),) if chosen.start < 30 else ()

    result = schedule(steps,(),(cook(),),event_starts=(30,),validate=check)
    assert not result.conflicts
    assert {row.step_id:row.start for row in result.placements} == {'early':0,'flexible':30}
    limited = schedule(steps,(),(cook(),),event_starts=(30,),validate=check,search_limit=10)
    assert not limited.search_complete and not limited.placements
    assert 'SEARCH_LIMIT' in {row.code for row in limited.conflicts}

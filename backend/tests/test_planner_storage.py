"""Synthetic phased storage: quantities follow reviewed rules, not compartment counts."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from fractions import Fraction

from app.modules.planner.batches import MealDemand, allocate
from app.modules.planner.safety import Storage, validate
from app.modules.planner.storage import Action, Milestone, Phases, build

BASE = datetime(2027,1,4,12,tzinfo=timezone.utc)


def reference():
    batch = allocate((MealDemand('dinner',BASE+timedelta(hours=1),D(600)),
                      MealDemand('lunch',BASE+timedelta(days=1,hours=1),D(400))),D(1000))[0]
    milestones = {'prepare':Milestone(BASE,BASE+timedelta(minutes=10)),
                  'cool':Milestone(BASE+timedelta(minutes=10),BASE+timedelta(minutes=20)),
                  'freeze':Milestone(BASE+timedelta(hours=2),BASE+timedelta(hours=2,minutes=10)),
                  'thaw':Milestone(BASE+timedelta(days=1),BASE+timedelta(days=1,minutes=10))}
    phases = Phases('prepare',frozenset(milestones),(
        Action('fridge',D(1000),'g','chilled','prepare',end_step='freeze',end_boundary='start',quantity_mode='linear_remaining'),
        Action('freezer',D(1000),'g','frozen','freeze',start_boundary='start',end_step='thaw',end_boundary='start',quantity_mode='linear_remaining'),
        Action('fridge',D(1000),'g','chilled','thaw',start_boundary='start',quantity_mode='linear_remaining')),
        'cool','freeze','thaw',BASE+timedelta(minutes=30))
    spaces = (Storage('fridge',D(1000),'g',True,('chilled',),True,'Synthetic capability'),
              Storage('freezer',D(400),'g',True,('frozen',),True,'Synthetic capability'))
    return batch,milestones,phases,spaces


def test_600_fresh_and_400_later_reserve_only_reviewed_remaining_space_without_resetting_history():
    batch,milestones,phases,spaces = reference()
    holds,conflicts = build('batch',batch,D(1000),milestones,phases)
    assert conflicts == () and validate((),(),spaces,holds) == ()
    assert [row.quantity for row in holds] == [Fraction(1000),Fraction(400),Fraction(400),Fraction(400)]
    assert holds[2].storage_id == 'freezer' and holds[2].start == milestones['freeze'].start
    assert holds[-1].end == batch.shares[-1].at+timedelta(microseconds=1)
    assert milestones['prepare'].end == BASE+timedelta(minutes=10)


def test_fixed_container_space_is_not_assumed_to_shrink_with_food():
    batch,milestones,phases,spaces = reference()
    phases = replace(phases,actions=tuple(replace(action,quantity_mode='fixed') for action in phases.actions))
    holds,conflicts = build('batch',batch,D(1000),milestones,phases)
    assert not conflicts
    assert any(row.reason == 'STORAGE_CAPACITY' for row in validate((),(),spaces,holds))
    assert any(row.reason == 'STORAGE_CAPABILITY_UNCONFIRMED' for row in validate((),(),
        (spaces[0],replace(spaces[1],capabilities_confirmed=False)),holds))


def test_missing_overlapping_and_late_cooling_phases_are_actionable():
    batch,milestones,phases,_ = reference()
    for changed,reason in [(replace(phases,actions=phases.actions[:-1]),'STORAGE_HISTORY_GAP'),
                           (replace(phases,cooling_latest_at=None),'COOLING_DEADLINE_UNKNOWN'),
                           (replace(phases,cooling_latest_at=BASE+timedelta(minutes=15)),'COOLING_DEADLINE'),
                           (replace(phases,actions=(replace(phases.actions[0],end_boundary='end'),*phases.actions[1:])), 'STORAGE_ACTION_OVERLAP')]:
        _,conflicts = build('batch',batch,D(1000),milestones,changed)
        assert reason in {row.reason for row in conflicts}


def test_fresh_only_partial_batch_omits_unused_storage_branches_and_retains_known_space():
    _,milestones,phases,spaces = reference()
    batch = allocate((MealDemand('fresh',BASE+timedelta(hours=1),D(600)),),D(1000))[0]
    holds,conflicts = build('fresh',batch,D(1000),{'prepare':milestones['prepare']},phases)
    assert not conflicts and len(holds) == 1 and holds[0].quantity == 600
    assert holds[0].storage_id == 'fridge' and validate((),(),spaces,holds) == ()


def test_processing_requires_confirmed_order_and_original_deadlines_remain_separate():
    batch,milestones,phases,_ = reference()
    changed = {**milestones,'thaw':Milestone(BASE+timedelta(hours=2),BASE+timedelta(hours=3))}
    _,conflicts = build('batch',batch,D(1000),changed,phases)
    assert 'THAWING_BEFORE_FREEZING' in {row.reason for row in conflicts}

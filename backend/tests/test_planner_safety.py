"""No inferred expiry, storage conversion or freezing extension."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

import pytest
from app.modules.planner.safety import Consumption, History, Hold, Storage, validate

BASE = datetime(2027, 1, 4, 12, tzinfo=timezone.utc)


def history(id='input'):
    return History(id, BASE, 'exclusive', BASE+timedelta(days=1), 'Synthetic reviewed rule', True)


def consume(at=BASE, inputs=('input',)):
    return Consumption('lunch', at, inputs)


def test_exclusive_deadline_checks_actual_lunch_not_only_cooking_time():
    row = history()
    assert validate((row,), (consume(row.use_by-timedelta(microseconds=1)),)) == ()
    for at in (row.use_by, row.use_by+timedelta(microseconds=1)):
        result = validate((row,), (consume(at),))
        assert [(x.code, x.subject_id, x.reason, x.related_id) for x in result] == [('EXPIRY', 'lunch', 'CONSUMPTION', 'input')]
    # Offset representations of the same instant have the same safety result.
    assert validate((row,), (consume(row.use_by.astimezone(timezone(timedelta(hours=2)))),)) == validate((row,), (consume(row.use_by),))


def test_preparation_does_not_replace_original_deadline_and_all_inputs_survive():
    short = replace(history('short'), prepared_at=BASE-timedelta(hours=1))
    long = replace(history('long'), use_by=BASE+timedelta(days=7))
    result = validate((short, long), (consume(BASE+timedelta(days=2), ('short', 'long')),))
    assert len(result) == 1 and result[0].related_id == 'short' and result[0].code == 'EXPIRY'
    assert short.use_by == BASE+timedelta(days=1)


def test_unknown_deadline_or_unreviewed_storage_blocks_even_before_consumption():
    rows = (replace(history('unknown'), deadline_policy='unknown', use_by=None),
            replace(history('unreviewed'), storage_confirmed=False),
            replace(history('source'), rule_source='  '))
    result = validate(rows, ())
    assert {row.reason for row in result} == {'DEADLINE_UNKNOWN', 'STORAGE_UNCONFIRMED'}
    nonperishable = replace(history(), deadline_policy='not_required', use_by=None)
    assert validate((nonperishable,), (consume(BASE+timedelta(days=365)),)) == ()


def test_freezing_requires_reviewed_suitability_cooling_and_thawing_but_never_extends_deadline():
    row = replace(history(), available_at=BASE+timedelta(hours=3), prepared_at=BASE-timedelta(hours=2),
                  cooled_at=BASE-timedelta(hours=1), frozen_at=BASE, thawed_at=BASE+timedelta(hours=2),
                  freezing_suitable=True, thawing_confirmed=True)
    assert validate((row,), (consume(BASE+timedelta(hours=4)),)) == ()
    assert validate((row,), (consume(row.use_by),))[0].code == 'EXPIRY'
    for changed, reason in [(replace(row, freezing_suitable=None), 'FREEZING_SUITABILITY'),
                            (replace(row, cooled_at=None), 'FREEZING_HISTORY'),
                            (replace(row, thawing_confirmed=False), 'THAWING_UNCONFIRMED'),
                            (replace(row, thawed_at=None), 'INPUT_NOT_THAWED'),
                            (replace(row, thawed_at=BASE-timedelta(hours=1)), 'THAWING_HISTORY')]:
        assert reason in {x.reason for x in validate((changed,), (consume(BASE+timedelta(hours=4)),))}


def test_invalid_history_and_missing_or_future_input_are_actionable():
    row = replace(history(), prepared_at=BASE+timedelta(hours=1), cooled_at=BASE-timedelta(hours=1))
    assert {'PREPARATION_AFTER_AVAILABILITY', 'COOLING_HISTORY'} <= {x.reason for x in validate((row,), ())}
    result = validate((history(),), (consume(BASE-timedelta(microseconds=1), ('input', 'absent')),))
    assert {x.reason for x in result} == {'INPUT_NOT_AVAILABLE', 'INPUT_HISTORY_MISSING'}
    expired_process = replace(history(), frozen_at=history().use_by)
    assert any(x.code == 'EXPIRY' and x.reason == 'FREEZING' for x in validate((expired_process,), ()))


def test_storage_capacity_is_half_open_and_unknown_units_never_convert_implicitly():
    space = Storage('cold', D(1000), 'g', True)
    first = Hold('first', 'cold', D(600), 'g', BASE, BASE+timedelta(hours=1))
    second = Hold('second', 'cold', D(400), 'g', BASE, BASE+timedelta(hours=2))
    later = Hold('later', 'cold', D(600), 'g', first.end, second.end)
    assert validate((), (), (space,), (first, second, later)) == ()
    result = validate((), (), (space,), (first, replace(second, quantity=D('400.00000000000000000000000000000000000000001'))))
    assert len(result) == 2 and all(x.reason == 'STORAGE_CAPACITY' for x in result)
    for storage, hold, reason in [(replace(space, capacity=None), first, 'STORAGE_CAPACITY_UNKNOWN'),
                                  (replace(space, confirmed=False), first, 'STORAGE_CAPACITY_UNKNOWN'),
                                  (space, replace(first, unit='ml'), 'STORAGE_UNIT_UNCONFIRMED'),
                                  (space, replace(first, storage_id='missing'), 'STORAGE_CAPACITY_UNKNOWN')]:
        assert validate((), (), (storage,), (hold,))[0].reason == reason


def test_history_inputs_and_quantities_are_strict():
    with pytest.raises(ValueError):
        replace(history(), available_at=BASE.replace(tzinfo=None))
    with pytest.raises(ValueError):
        replace(history(), deadline_policy='unknown')
    with pytest.raises(ValueError):
        validate((history(), history()), ())
    for quantity in (D(0), D(-1), D('NaN'), D('Infinity'), 1):
        with pytest.raises(ValueError):
            Storage('freezer', quantity, 'g', True)


def test_storage_states_require_reviewed_capability_and_cannot_share_incompatible_modes():
    frozen = Storage('cold',D(1000),'g',True,('frozen','chilled'),True,'Synthetic reviewed capability')
    first = Hold('frozen','cold',D(100),'g',BASE,BASE+timedelta(hours=1),'frozen')
    second = Hold('chilled','cold',D(100),'g',BASE,BASE+timedelta(hours=1),'chilled')
    assert validate((),(),(frozen,),(first,)) == ()
    result = validate((),(),(frozen,),(first,second))
    assert all(row.reason == 'STORAGE_STATE_CONFLICT' for row in result)
    assert validate((),(),(frozen,),(first,replace(second,start=first.end,end=first.end+timedelta(hours=1)))) == ()
    assert validate((),(),(replace(frozen,capabilities_confirmed=False),),(first,))[0].reason == 'STORAGE_CAPABILITY_UNCONFIRMED'


def test_fold_instants_compare_by_actual_time_even_with_identical_zoneinfo_objects():
    from zoneinfo import ZoneInfo
    zone = ZoneInfo('Europe/Berlin')
    first = datetime(2027,10,31,2,30,tzinfo=zone,fold=0)
    second = first.replace(fold=1)
    row = replace(history(),available_at=first,use_by=second)
    assert validate((row,),(consume(first),)) == ()
    assert validate((row,),(consume(second),))[0].code == 'EXPIRY'


def test_exact_proportional_space_does_not_invent_a_capacity_shortage_at_recurring_ratios():
    from fractions import Fraction
    space = Storage('cold',D(1000),'g',True)
    holds = (Hold('one','cold',Fraction(1000,3),'g',BASE,BASE+timedelta(hours=1)),
             Hold('two','cold',Fraction(2000,3),'g',BASE,BASE+timedelta(hours=1)))
    assert validate((),(),(space,),holds) == ()
    assert any(row.reason == 'STORAGE_CAPACITY' for row in validate((),(),(space,),
        (holds[0],replace(holds[1],quantity=holds[1].quantity+Fraction(1,10**50)))))


def test_known_metric_storage_units_convert_exactly_without_mass_volume_or_density_guesses():
    held = Hold('food','cold',D(600),'g',BASE,BASE+timedelta(hours=1))
    assert validate((),(),(Storage('cold',D('0.6'),'kg',True),),(held,)) == ()
    assert any(row.reason == 'STORAGE_CAPACITY' for row in validate((),(),(Storage('cold',D('0.5999'),'kg',True),),(held,)))
    assert validate((),(),(Storage('cold',D(1),'l',True),),(replace(held,quantity=D(1000),unit='ml'),)) == ()
    assert validate((),(),(Storage('cold',D(1),'l',True),),(held,))[0].reason == 'STORAGE_UNIT_UNCONFIRMED'

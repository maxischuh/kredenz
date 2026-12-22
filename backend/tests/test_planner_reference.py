"""Small deterministic references; scheduling approval remains separate."""
from datetime import date
from decimal import Decimal as D, localcontext
from dataclasses import replace

import pytest
from app.modules.planner import scoring as score
from app.modules.planner.search import Candidate, Slot, Conflict, enumerate_assignments


def slots():
    candidates = (Candidate('recipe-b', D(80)), Candidate('recipe-a', D(100)))
    return (Slot('monday', date(2027, 1, 4), 'dinner', candidates),
            Slot('tuesday', date(2027, 1, 5), 'dinner', candidates))


def test_two_days_two_candidates_enumerate_four_and_lock_reduces_to_two():
    full = enumerate_assignments(slots())
    assert full.complete and len(full.assignments) == 4 and not full.conflicts
    assert full.assignments[0].choices == (('monday', 'recipe-a'), ('tuesday', 'recipe-a'))
    locked = enumerate_assignments((replace(slots()[0], locked_id='recipe-b'), slots()[1]))
    assert locked.complete and len(locked.assignments) == 2
    assert all(assignment.choices[0] == ('monday', 'recipe-b') for assignment in locked.assignments)


def test_missing_or_ineligible_locked_candidate_is_a_lock_conflict():
    result = enumerate_assignments((replace(slots()[0], locked_id='not-eligible'),))
    assert not result.assignments and result.conflicts == (Conflict('LOCK_CONFLICT', 'monday'),)
    empty = enumerate_assignments((replace(slots()[0], candidates=()),))
    assert empty.conflicts == (Conflict('NO_MATCH', 'monday'),)


def test_candidate_and_slot_input_order_do_not_change_results():
    original = enumerate_assignments(slots())
    reversed_inputs = tuple(replace(slot, candidates=slot.candidates[::-1]) for slot in slots()[::-1])
    assert enumerate_assignments(reversed_inputs) == original


def test_search_limit_is_disclosed_and_never_relaxes_a_lock_or_validator():
    result = enumerate_assignments(slots(), node_limit=3)
    assert not result.complete and Conflict('SEARCH_LIMIT') in result.conflicts
    assert result.visited_nodes <= 3
    checked = enumerate_assignments(slots(), validate=lambda assignment: (
        (Conflict('EQUIPMENT', 'monday'),) if assignment.choices[0][1] == 'recipe-a' else ()))
    assert len(checked.assignments) == 2
    assert checked.conflicts == (Conflict('EQUIPMENT', 'monday'),)
    assert all(assignment.choices[0][1] == 'recipe-b' for assignment in checked.assignments)


def test_many_slots_do_not_hit_python_recursion_limit_and_output_is_bounded():
    many = tuple(Slot(str(i), date(2027, 1, 4), str(i), (Candidate('only'),)) for i in range(1200))
    result = enumerate_assignments(many)
    assert result.complete and len(result.assignments) == 1
    assert len(result.assignments[0].choices) == 1200
    assert enumerate_assignments((), node_limit=1).assignments == ()
    for value in [0, -1, True, 100001]:
        with pytest.raises(ValueError):
            enumerate_assignments(slots(), node_limit=value)


def test_invalid_reference_identities_are_not_silently_merged():
    with pytest.raises(ValueError):
        enumerate_assignments((slots()[0], slots()[0]))
    with pytest.raises(ValueError):
        enumerate_assignments((replace(slots()[0], candidates=(Candidate('x'), Candidate('x'))),))
    for value in [D('NaN'), D('-1'), D('101')]:
        with pytest.raises(ValueError):
            Candidate('x', value)


def test_preference_is_per_production_and_unknowns_stay_unknown():
    assert score.preference((D(80), D(100))) == 90
    assert score.preference((D(0),)) == 0
    assert score.preference(()) is None
    assert score.preference((D(80), None)) is None
    with pytest.raises(ValueError):
        score.preference((D(101),))


def test_nutrition_uses_only_configured_targets_and_requires_complete_person_days():
    day = score.PersonDay(D(30), D(10), D(60), D(10), True)
    assert score.nutrition((day,)) == 75
    assert score.nutrition((replace(day, protein=D(120)),)) == 100
    assert score.nutrition((replace(day, complete=False),)) is None
    assert score.nutrition((replace(day, fibre=None),)) is None
    assert score.nutrition((replace(day, fibre_target=None),)) == 50
    assert score.nutrition((replace(day, protein_target=None, fibre_target=None),)) is None
    assert score.nutrition((replace(day, protein=D(0), fibre=D(0)),)) == 0
    with pytest.raises(ValueError):
        score.nutrition((replace(day, protein_target=D(0)),))


def test_time_clamps_and_missing_or_zero_denominators_are_omitted():
    assert score.time_score(30, 60) == 50
    assert score.time_score(0, 60) == 100
    assert score.time_score(90, 60) == 0
    assert score.time_score(0, 0) is None
    assert score.time_score(None, 60) is None
    with localcontext() as context:
        context.prec = 40
        assert score.time_score(1, 3) == D(100)-D(100)/3


def test_reuse_scores_saved_operations_against_an_explicit_baseline():
    assert score.reuse(3, 4) == 75
    assert score.reuse(0, 4) == 0
    assert score.reuse(0, 0) is None
    assert score.reuse(None, 4) is None
    with pytest.raises(ValueError):
        score.reuse(5, 4)


def test_variety_uses_dinners_and_clamps_to_the_metric_range():
    assert score.variety(2, 4) == 50
    assert score.variety(4, 4) == 100
    assert score.variety(6, 4) == 100
    assert score.variety(0, 0) is None
    assert score.variety(None, 4) is None


def test_waste_uses_only_confirmed_purchased_perishable_grams_used_in_time():
    assert score.waste(D(600), D(1000)) == 60
    assert score.waste(0, 1000) == 0
    assert score.waste(0, 0) is None
    assert score.waste(None, 1000) is None
    with pytest.raises(ValueError):
        score.waste(1001, 1000)


def test_missing_coverage_omits_the_same_metric_for_all_alternatives():
    metrics = {'a': {'preference': D(80), 'nutrition': D(100)},
               'b': {'preference': D(100), 'nutrition': None}}
    ranked = score.compare(metrics)
    assert [row.id for row in ranked] == ['b', 'a']
    assert [row.score for row in ranked] == [100, 80]
    assert all(row.included == ('preference',) and 'nutrition' in row.omitted for row in ranked)
    assert all(row.score is None for row in score.compare({'a': {}, 'b': {}}))


def test_mode_weights_renormalize_and_custom_settings_are_explicit():
    assert score.weights('diverse')['variety'] == 35
    assert score.weights('efficient')['reuse'] == 40
    assert score.weights('quick')['time'] == 45
    assert sum(score.weights('balanced').values()) == 100
    metrics = {'a': {'preference': D(100), 'variety': D(0)}, 'b': {'preference': D(50), 'variety': D(100)}}
    assert score.compare(metrics, 'diverse')[0].id == 'b'
    assert score.compare(metrics, custom={'preference': 100, 'variety': 0})[0].id == 'a'
    for mode, custom in [('unknown', None), ('balanced', {'price': 10}), ('balanced', {'preference': -1}),
                         ('balanced', {key: 0 for key in score.METRICS})]:
        with pytest.raises(ValueError):
            score.weights(mode, custom)


def test_ties_use_known_person_minutes_then_stable_date_recipe_keys():
    metrics = {'a': {'preference': D(80)}, 'b': {'preference': D(80)}}
    assert score.compare(metrics, person_minutes={'a': D(20), 'b': D(10)})[0].id == 'b'
    # Unknown time is omitted for everyone, including the time tie-break.
    assert score.compare(metrics, person_minutes={'a': None, 'b': D(10)})[0].id == 'a'
    assert score.compare(metrics, stable_keys={'a': ('2027-01-05', 'a'), 'b': ('2027-01-04', 'b')})[0].id == 'b'
    assert score.compare(dict(reversed(list(metrics.items())))) == score.compare(metrics)
    with pytest.raises(ValueError):
        score.compare({'a': {'preference': D('NaN')}})

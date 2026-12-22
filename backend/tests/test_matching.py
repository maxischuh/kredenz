import json
from pathlib import Path
from decimal import Decimal
import pytest
from app.modules.rounds.matching import evaluate

CASES = json.loads((Path(__file__).parents[2] / 'tests/fixtures/cases.json').read_text())['matching']


@pytest.mark.parametrize('case', CASES)
def test_documented_matching_cases(case):
    result = evaluate(case['voters'], case['votes'])
    assert result.status == case['status']
    assert result.score == (Decimal(case['score']) if case['score'] is not None else None)


def test_priority_unique_voters_and_nonparticipants():
    assert evaluate(['a','b','c'], {'a':'maybe','b':'no'}).status == 'rejected'
    assert evaluate(['a','b'], {'a':'maybe'}).status == 'pending'
    assert evaluate(['a','a','b'], {'a':'favorite','b':'yes','outsider':'no'}).score == 90
    assert evaluate([], {'outsider':'no'}).status == 'manual'


def test_personal_deck_order_is_stable_and_preserves_every_recipe():
    from app.modules.rounds.matching import order_recipe_ids
    recipes=list(range(25))
    first=order_recipe_ids('round-a','voter-a',recipes)
    assert first==order_recipe_ids('round-a','voter-a',reversed(recipes))
    assert sorted(first)==recipes
    assert first!=order_recipe_ids('round-a','voter-b',recipes)
    assert first!=order_recipe_ids('round-b','voter-a',recipes)

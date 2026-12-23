"""How many cards people see until the week is covered."""
from random import Random

import pytest

from app.modules.rounds import dealing
from conftest import migrate
from test_imports import imports_api  # noqa: F401
from test_week_flow import WEEK, library

CARDS = [f'dish-{index:02}' for index in range(22)]


def swipe(cards, votes, voters, voter, needed, choose):
    """Answer every due card like a person would and return what was shown."""
    shown = []
    while following := dealing.due(cards, votes, voters, voter, needed):
        shown.append(following[0])
        votes.setdefault(following[0], {})[voter] = choose(following[0])
    return shown


def test_one_person_stops_at_exactly_the_needed_dishes():
    votes = {}
    assert dealing.remaining(CARDS, votes, ['a'], 'a', 4) == dealing.Swipes(4, 22)
    assert len(swipe(CARDS, votes, ['a'], 'a', 4, lambda card: 'yes')) == 4
    assert dealing.found(CARDS, votes, ['a']) == CARDS[:4]


def test_the_second_person_only_sees_what_can_still_match():
    votes, voters = {}, ['a', 'b']
    first = swipe(CARDS, votes, voters, 'a', 7, lambda card: 'no' if card == CARDS[0] else 'maybe')
    assert len(first) == 12 and dealing.due(CARDS, votes, voters, 'a', 7) == []
    assert dealing.remaining(CARDS, votes, voters, 'b', 7).least == 7
    # The dish with a no is gone and the vote ends with the seventh match.
    assert swipe(CARDS, votes, voters, 'b', 7, lambda card: 'yes') == CARDS[1:8]
    assert len(dealing.found(CARDS, votes, voters)) == 7
    assert dealing.due(CARDS, votes, voters, 'a', 7) == []


def test_without_a_match_both_get_new_cards():
    votes, voters = {}, ['a', 'b']
    swipe(CARDS, votes, voters, 'a', 2, lambda card: 'yes')
    second = swipe(CARDS, votes, voters, 'b', 2, lambda card: 'no' if card in CARDS[:3] else 'favorite')
    assert second == CARDS[:6]
    assert swipe(CARDS, votes, voters, 'a', 2, lambda card: 'yes') == CARDS[3:5]
    assert dealing.found(CARDS, votes, voters) == CARDS[3:5]


def test_a_changed_mind_brings_the_card_back():
    votes = {card: {'a': 'yes', 'b': 'yes'} for card in CARDS[:2]}
    assert dealing.due(CARDS, votes, ['a', 'b'], 'b', 2) == []
    del votes[CARDS[1]]['b']
    assert dealing.due(CARDS, votes, ['a', 'b'], 'b', 2)[0] == CARDS[1]


def test_outsiders_and_unneeded_types_cost_nothing():
    assert dealing.due(CARDS, {}, ['a'], 'c', 3) == [] and dealing.due(CARDS, {}, ['a'], 'a', 0) == []
    assert dealing.due(CARDS, {CARDS[0]: {'c': 'no'}}, ['a'], 'a', 1)[0] == CARDS[0]


def test_estimate_follows_the_week_and_a_small_library():
    week = {'main': 7, 'breakfast': 2, 'dessert': 0}
    assert dealing.estimate(week, 1) == dealing.Swipes(9, 18)
    assert dealing.estimate(week, 2) == dealing.Swipes(14, 28)
    assert dealing.estimate(week, 2, {'main': 5, 'breakfast': 40}) == dealing.Swipes(8, 11)


@pytest.mark.parametrize('people', [1, 2, 3, 4])
@pytest.mark.parametrize('seed', range(20))
def test_every_vote_ends_covered_or_with_all_cards_used(people, seed):
    random, voters, votes = Random(seed), list(range(people)), {}
    needed = random.randint(1, 7)
    for _ in range(100):
        waiting = [voter for voter in voters if dealing.due(CARDS, votes, voters, voter, needed)]
        if not waiting:
            break
        voter = random.choice(waiting)
        estimate = dealing.remaining(CARDS, votes, voters, voter, needed)
        assert 1 <= estimate.least <= estimate.most <= len(CARDS)
        shown = swipe(CARDS, votes, voters, voter, needed, lambda card: random.choice(['yes', 'favorite', 'maybe', 'no']))
        assert len(shown) == len(set(shown)) <= estimate.most
    else:
        pytest.fail('The vote never ended')
    agreed = dealing.found(CARDS, votes, voters)
    assert len(agreed) == needed or all('no' in votes[card].values() or card in agreed for card in CARDS)


def test_votes_from_before_0027_get_a_type_and_keep_their_choices(imports_api):
    settings, engine, ids, _, a = imports_api
    library(a, ids['x'], mains=3, others=1)
    root = f'/api/v1/households/{ids["x"]}'
    cards = a.get(root+'/recipes').json()['items']
    created = a.post(root+'/rounds', json={'week_start': WEEK, 'membership_ids': [str(ids['ax'])], 'recipe_ids': [card['id'] for card in cards]}).json()
    path = f'{root}/rounds/{created["id"]}'
    breakfast = next(card['id'] for card in cards if card['title'] == 'breakfast 0')
    assert a.put(f'{path}/votes/{breakfast}', json={'choice': 'yes'}).status_code == 200
    migrate(settings, '0026', 'downgrade')
    migrate(settings)
    after = a.get(path).json()
    assert [(item['recipe']['id'], item['dish_type'], item['choice']) for item in after['own_choices']] == [(breakfast, 'breakfast', 'yes')]
    assert after['status'] == 'vote' and after['queue'][0]['dish_type'] == 'main'

"""From a small deck over the vote to a filled week and its shopping list."""
from collections import Counter, defaultdict
from decimal import Decimal

import pytest

from app.modules.plans.filling import blocks
from app.modules.plans.needs import shares
from app.modules.planner.search import Candidate, Slot, enumerate_assignments
from datetime import date
from test_accounts import client
from test_imports import imports_api  # noqa: F401
from test_recipe_agent import book, ingredient, send

WEEK = '2027-01-04'


@pytest.mark.parametrize(('dishes', 'wanted', 'expected'), [(0, 7, []), (7, 7, [1]*7), (4, 4, [2, 2, 2, 1]), (3, 7, [2, 2, 2]), (2, 2, [4, 3]), (1, 7, [2])])
def test_cooking_days_per_dish(dishes, wanted, expected):
    assert blocks(dishes, wanted) == expected


def test_portion_shares_keep_the_total():
    assert [amount for _, amount in shares(Decimal(4), ('a', 'b', 'c'))] == [Decimal('1.3333'), Decimal('1.3333'), Decimal('1.3334')]
    assert shares(Decimal(0), ('a',)) == []


def test_distinct_search_never_repeats_a_dish():
    options = tuple(Candidate(f'r{index}', Decimal(100)) for index in range(8))
    found = enumerate_assignments(tuple(Slot(str(day), date(2027, 1, 4+day), 'dinner', options) for day in range(7)), node_limit=2000, distinct=True)
    assert found.assignments and all(len({choice for _, choice in item.choices}) == 7 for item in found.assignments)


def library(api, household, mains=20, others=6):
    recipes = [book(f'book:m:{index}', f'Hauptgericht {index:02}', servings={'amount': 4, 'basis': 'stated'}, parts=['reis kochen'] if index % 2 else []) for index in range(mains)]
    for kind in ('breakfast', 'snack', 'dessert', 'sauce'):
        recipes += [book(f'book:{kind}:{index}', f'{kind} {index}', dish_types=[kind], servings={'amount': 8, 'basis': 'stated'}) for index in range(others)]
    recipes.append(book('book:unknown', 'Ohne Portionen', servings=None))
    assert send(api, household, *recipes).json()['failed'] == 0


def week(api, root, start=WEEK):
    return api.get(f'{root}/rounds/week?week_start={start}').json()


def begin(api, root, start=WEEK, **body):
    response = api.post(root+'/rounds', json={'week_start': start, **body})
    assert response.status_code == 201, response.text
    return root+'/rounds/'+response.json()['id']


def swipe(api, path, choose=lambda card: 'yes'):
    """Answer cards until this person is done and return them."""
    shown = []
    while queue := api.get(path).json()['queue']:
        shown.append(queue[0])
        assert api.put(f'{path}/votes/{queue[0]["recipe"]["id"]}', json={'choice': choose(queue[0])}).status_code == 200
    return shown


def save_needs(api, root, **changes):
    needs = api.get(root+'/week-needs').json()
    body = {key: value for key, value in needs.items() if key not in ('revision', 'members', 'swipes')} | {'expected_revision': needs['revision'], **changes}
    return api.put(root+'/week-needs', json=body)


def count(cards):
    return Counter(card['dish_type'] for card in cards)


def test_a_week_says_what_it_needs_before_anyone_votes(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    assert week(a, root)['swipes'] == {'least': 0, 'most': 0}
    assert a.post(root+'/rounds', json={'week_start': WEEK}).json()['error']['code'] == 'NO_MORE_RECIPES'
    library(a, ids['x'])
    first = week(a, root)
    assert first['round'] is None and first['plan'] is None and first['without_servings'] == 1
    assert {goal['dish_type']: goal['needed'] for goal in first['goals']} == {'main': 7, 'breakfast': 2, 'snack': 1, 'dessert': 1}
    # Two people: half as many again to like, twice that to look at, limited by the 20 mains there are.
    assert first['swipes'] == {'least': 11+3+2+2, 'most': 20+6+4+4}
    assert a.get(f'{root}/rounds/week?week_start=2027-01-05').status_code == 422
    needs = a.get(root+'/week-needs').json()
    assert (needs['revision'], needs['lunch_portions'], needs['dinner_portions'], needs['mains'], needs['sides']) == (0, '2', '2', 7, 0)
    saved = save_needs(a, root, mains=3, desserts=0)
    assert saved.status_code == 200 and saved.json()['mains'] == 3 and saved.json()['swipes'] == {'least': 5+3+2, 'most': 20}, saved.text
    assert save_needs(a, root, expected_revision=0).status_code == 409
    assert week(a, root)['swipes'] == {'least': 10, 'most': 20}
    path = begin(a, root)
    created = a.get(path).json()
    assert created['remaining'] == {'least': 10, 'most': 20} and len(created['queue']) == 3 and len(created['membership_ids']) == 2
    assert a.post(path+'/more').json()['queue'] == created['queue']  # nothing is missing yet
    assert 'Ohne Portionen' not in str(created)


def test_a_full_week_takes_few_votes_and_becomes_a_shopping_list(imports_api):
    _, _, ids, app, a = imports_api
    root, b = f'/api/v1/households/{ids["x"]}', client(app, 'b')
    library(a, ids['x'])
    path = begin(a, root)
    assert a.post(path+'/plan').json()['error']['code'] == 'ROUND_INCOMPLETE'
    first = a.get(path).json()['queue'][0]['recipe']['id']
    shown = swipe(a, path, lambda card: 'no' if card['recipe']['id'] == first else 'favorite' if card['recipe']['title'].endswith('5') else 'yes')
    assert count(shown) == {'main': 12, 'breakfast': 3, 'snack': 2, 'dessert': 2}
    assert a.get(path).json()['status'] == 'waiting' and a.post(path+'/plan').status_code == 409
    second = swipe(b, path, lambda card: 'maybe')
    # Only dishes the first person liked, their favourites first, and only until the week is covered.
    assert count(second) == {'main': 7, 'breakfast': 2, 'snack': 1, 'dessert': 1} and first not in str(second)
    assert {card['recipe']['id'] for card in second} <= {card['recipe']['id'] for card in shown}
    favourites = [card['recipe']['title'].endswith('5') for card in second if card['dish_type'] == 'main']
    assert favourites == sorted(favourites, reverse=True)
    done = a.get(path).json()
    assert done['status'] == 'ready' and done['remaining'] == {'least': 0, 'most': 0}
    assert {group['dish_type']: (len(group['found']), group['needed']) for group in done['groups']} == {'main': (7, 7), 'breakfast': (2, 2), 'snack': (1, 1), 'dessert': (1, 1)}
    # What one person said never reaches the other, not even that a dish was refused.
    assert first not in str(b.get(path).json()) and 'rejected' not in b.get(path+'/results').text
    filled = a.post(path+'/plan')
    assert filled.status_code == 201, filled.text
    plan, gaps = filled.json()['plan'], filled.json()['gaps']
    assert gaps == [] and plan['state'] == 'draft' and plan['conflicts'] == []
    assert week(b, root)['plan'] == {'id': plan['id'], 'state': 'draft'}
    served = defaultdict(dict)
    for meal in plan['meals']:
        served[meal['local_date']].setdefault(meal['slot'], []).append(meal['title'])
        assert all(diner['portions'] == '1' for diner in meal['diners']) and len(meal['diners']) == 2
    days = sorted(served)
    assert len(days) == 7 and all('Hauptgericht' in served[day]['dinner'][0] for day in days)
    assert len({served[day]['dinner'][0] for day in days}) == 7
    # Every dish is cooked for a dinner first; lunch is what the evening before left. Nothing is cooked for Monday's lunch.
    assert 'lunch' not in served[days[0]]
    assert [served[day]['lunch'] for day in days[1:]] == [served[day]['dinner'] for day in days[:-1]]
    assert Counter(slot for day in days for slot in served[day])['breakfast'] == 2
    # Seven dinners and six lunches for two.
    assert sum(Decimal(diner['portions']) for meal in plan['meals'] if meal['slot'] in ('lunch', 'dinner') for diner in meal['diners']) == 26
    shared = a.get(f'{root}/plans/{plan["id"]}/shared-parts').json()
    assert [part['name'] for part in shared][-1] in ('reis kochen', 'zwiebeln würfeln')
    # More dishes for later weeks must not block the draft that is already there.
    assert save_needs(a, root, desserts=3).status_code == 200
    assert a.get(path).json()['status'] == 'vote'
    confirmed = a.post(f'{root}/plans/{plan["id"]}/confirm', json={'expected_revision': plan['revision']})
    assert confirmed.status_code == 200, confirmed.text
    assert week(a, root)['plan']['state'] == 'confirmed'
    shopping = a.post(f'{root}/plans/{plan["id"]}/shopping/recalculate', json={'expected_revision': confirmed.json()['revision'], 'expected_list_revision': 0})
    assert shopping.status_code == 200, shopping.text
    items = [item for section in shopping.json()['sections'] for item in section['items']]
    assert shopping.json()['conflicts'] == []
    lentils = [item for item in items if item['label'] == 'Testlinse']
    # 250 g per recipe, scaled by portions/base: 26/4 mains, 4/8 breakfasts, 6/8 snack and 4/8 dessert.
    assert len(lentils) == 1 and Decimal(lentils[0]['gross_qty']) == Decimal('250')*(Decimal('6.5')+Decimal('0.5')+Decimal('0.75')+Decimal('0.5'))
    assert 'Salz' not in [item['label'] for item in items]


def test_too_few_matches_ask_for_new_cards(imports_api):
    _, _, ids, app, a = imports_api
    root, b = f'/api/v1/households/{ids["x"]}', client(app, 'b')
    library(a, ids['x'], mains=9, others=0)
    save_needs(a, root, mains=2, breakfasts=0, snacks=0, desserts=0)
    path = begin(a, root)
    seen = swipe(a, path) + swipe(b, path, lambda card: 'no') + swipe(a, path, lambda card: 'no')
    short = a.get(path).json()
    assert len({card['recipe']['id'] for card in seen}) == 6
    assert short['status'] == 'short' and short['more_available'] is True and short['groups'][0]['found'] == []
    again = b.post(path+'/more').json()
    assert again['status'] == 'vote' and again['remaining'] == {'least': 3, 'most': 3}
    assert not {card['recipe']['id'] for card in again['queue']} & {card['recipe']['id'] for card in seen}
    # A double tap deals nothing twice.
    assert a.post(path+'/more').json()['revision'] == again['revision']
    swipe(a, path, lambda card: 'no')
    assert a.get(path).json()['more_available'] is False
    assert a.post(path+'/more').json()['error']['code'] == 'NO_MORE_RECIPES'
    # A reconsidered no opens the dish for the other person again.
    a.put(f'{path}/votes/{again["queue"][0]["recipe"]["id"]}', json={'choice': 'yes'})
    assert b.get(path).json()['queue'][0]['recipe']['id'] == again['queue'][0]['recipe']['id']


def test_side_dishes_join_dinner(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    send(a, ids['x'], *(book(f'book:s:{index}', f'Beilage {index}', dish_types=['side'], servings={'amount': 4, 'basis': 'stated'}) for index in range(4)),
         *(book(f'book:m:{index}', f'Hauptgericht {index}', servings={'amount': 4, 'basis': 'stated'}) for index in range(8)))
    save_needs(a, root, mains=4, sides=2, breakfasts=0, snacks=0, desserts=0, dinner_portions='3')
    path = begin(a, root, membership_ids=[str(ids['ax'])])
    assert count(swipe(a, path)) == {'main': 4, 'side': 2}
    filled = a.post(path+'/plan').json()
    sides = [meal for meal in filled['plan']['meals'] if meal['title'].startswith('Beilage')]
    assert filled['gaps'] == [] and [meal['slot'] for meal in sides] == ['dinner']*2
    assert all(sum(Decimal(diner['portions']) for diner in meal['diners']) == 3 for meal in sides)


def test_a_dish_added_by_hand_only_warns(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    library(a, ids['x'], mains=12, others=0)
    save_needs(a, root, mains=2, breakfasts=0, snacks=0, desserts=0)
    path = begin(a, root, membership_ids=[str(ids['ax'])])
    seen = {card['recipe']['id'] for card in swipe(a, path)}
    plan = a.post(path+'/plan').json()['plan']
    extra = next(card for card in a.get(root+'/recipes').json()['items'] if card['id'] not in seen and card['servings'])
    version = a.get(f'{root}/recipes/{extra["id"]}').json()['recipe_version_id']
    changed = a.patch(f'{root}/plans/{plan["id"]}', json={'expected_revision': plan['revision'], 'meals': [
        {'local_date': WEEK, 'slot': 'snack', 'production_key': 'extra', 'recipe_version_id': version, 'diners': [{'membership_id': str(ids['ax']), 'portions': '1'}]}]})
    assert changed.status_code == 200, changed.text
    assert [(item['code'], item['severity']) for item in changed.json()['conflicts']] == [('RECIPE_OUTSIDE_ROUND', 'warning')]
    assert a.post(f'{root}/plans/{plan["id"]}/confirm', json={'expected_revision': changed.json()['revision']}).status_code == 200


def test_missing_winners_are_reported_not_invented(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    send(a, ids['x'], book('book:m:1', 'Einziges Gericht', servings={'amount': 4, 'basis': 'stated'}))
    path = begin(a, root, membership_ids=[str(ids['ax'])])
    swipe(a, path)
    assert a.get(path).json()['status'] == 'short'
    filled = a.post(path+'/plan').json()
    assert {gap['dish_type']: gap['missing'] for gap in filled['gaps']} == {'main': 5, 'breakfast': 2, 'snack': 1, 'dessert': 1}
    assert len(filled['plan']['productions']) == 1


def test_recent_and_rejected_dishes_come_last_and_open_matches_first(imports_api):
    _, _, ids, app, a = imports_api
    root, b = f'/api/v1/households/{ids["x"]}', client(app, 'b')
    library(a, ids['x'], mains=16, others=0)
    save_needs(a, root, mains=2, breakfasts=0, snacks=0, desserts=0)
    previous = begin(a, root, '2026-12-28')
    refused = a.get(previous).json()['queue'][0]['recipe']['id']
    swipe(a, previous, lambda card: 'no' if card['recipe']['id'] == refused else 'yes')
    swipe(b, previous)
    agreed = {card['id'] for card in a.get(previous).json()['groups'][0]['found']}
    order = [card['recipe']['id'] for card in swipe(a, begin(a, root), lambda card: 'no')]
    assert set(order[:2]) == agreed and refused not in order


def test_lunch_follows_dinner_and_skips_a_dish_that_does_not_keep(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    # As many dishes as dinners: with more, the vote could end before the fresh one is dealt.
    send(a, ids['x'], *(book(f'book:m:{index}', f'Hauptgericht {index}', servings={'amount': 4, 'basis': 'stated'}, good_leftover=index != 3) for index in range(7)))
    save_needs(a, root, breakfasts=0, snacks=0, desserts=0)
    path = begin(a, root, membership_ids=[str(ids['ax'])])
    swipe(a, path, lambda card: 'favorite' if card['recipe']['title'] == 'Hauptgericht 3' else 'yes')
    meals = a.post(path+'/plan').json()['plan']['meals']
    dinner, lunch = ({(date.fromisoformat(meal['local_date'])-date(2027, 1, 4)).days: meal['title'] for meal in meals if meal['slot'] == slot} for slot in ('dinner', 'lunch'))
    fresh = next(day for day, title in dinner.items() if title == 'Hauptgericht 3')
    assert sorted(dinner) == list(range(7)) and 0 not in lunch
    for day, title in lunch.items():
        assert title == dinner[day-2 if day-1 == fresh and day > 1 else day-1]


def test_a_household_without_dinners_cooks_for_lunch(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    library(a, ids['x'], mains=9, others=0)
    save_needs(a, root, dinner_portions='0', breakfasts=0, snacks=0, desserts=0)
    path = begin(a, root, membership_ids=[str(ids['ax'])])
    swipe(a, path)
    meals = a.post(path+'/plan').json()['plan']['meals']
    assert len(meals) == 7 and {meal['slot'] for meal in meals} == {'lunch'}

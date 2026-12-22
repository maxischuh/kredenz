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


def deck(api, root, seed=0):
    return api.get(f'{root}/rounds/suggestion?week_start={WEEK}&seed={seed}').json()['groups']


def start(api, ids, root, groups, week=WEEK):
    response = api.post(root+'/rounds', json={'week_start': week, 'membership_ids': [str(ids['ax']), str(ids['bx'])],
                                             'recipe_ids': [recipe['id'] for group in groups for recipe in group['recipes']]})
    assert response.status_code == 201, response.text
    return response.json()


def test_deck_covers_the_week_and_nothing_more(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    library(a, ids['x'])
    groups = {group['dish_type']: group for group in deck(a, root)}
    assert {kind: len(group['recipes']) for kind, group in groups.items()} == {'main': 14, 'breakfast': 4, 'snack': 2, 'dessert': 2}
    assert groups['main']['without_servings'] == 1 and 'Ohne Portionen' not in str(groups)
    assert deck(a, root) == list(groups.values())
    assert deck(a, root, 1) != list(groups.values())
    assert a.get(f'{root}/rounds/suggestion?week_start=2027-01-05').status_code == 422
    needs = a.get(root+'/week-needs').json()
    assert (needs['revision'], needs['lunch_portions'], needs['dinner_portions'], needs['mains']) == (0, '2', '2', 7)
    body = {**{key: needs[key] for key in ('lunch_portions', 'dinner_portions', 'breakfasts', 'snacks')}, 'expected_revision': 0, 'mains': 3, 'desserts': 0}
    saved = a.put(root+'/week-needs', json=body)
    assert saved.status_code == 200 and saved.json()['mains'] == 3, saved.text
    assert a.put(root+'/week-needs', json=body).status_code == 409
    assert {group['dish_type']: len(group['recipes']) for group in deck(a, root)} == {'main': 6, 'breakfast': 4, 'snack': 2, 'dessert': 0}


def test_votes_fill_a_scaled_week_with_shopping(imports_api):
    _, _, ids, app, a = imports_api
    root, b = f'/api/v1/households/{ids["x"]}', client(app, 'b')
    library(a, ids['x'])
    groups = deck(a, root)
    record = start(a, ids, root, groups)
    path = root+'/rounds/'+record['id']
    assert a.post(path+'/plan').json()['error']['code'] == 'ROUND_INCOMPLETE'
    mains = [recipe['id'] for group in groups if group['dish_type'] == 'main' for recipe in group['recipes']]
    vetoed, unsure = mains[0], mains[1]
    for recipe in record['recipes']:
        a.put(f'{path}/votes/{recipe["id"]}', json={'choice': 'no' if recipe['id'] == vetoed else 'yes'})
        b.put(f'{path}/votes/{recipe["id"]}', json={'choice': 'maybe' if recipe['id'] == unsure else 'favorite'})
    filled = a.post(path+'/plan')
    assert filled.status_code == 201, filled.text
    plan, gaps = filled.json()['plan'], filled.json()['gaps']
    assert gaps == [] and plan['state'] == 'draft' and plan['conflicts'] == []
    titles = {recipe['id']: recipe['title'] for recipe in record['recipes']}
    assert titles[vetoed] not in str(plan) and titles[unsure] not in str(plan)
    served = defaultdict(dict)
    for meal in plan['meals']:
        served[meal['local_date']].setdefault(meal['slot'], []).append(meal['title'])
        assert all(diner['portions'] == '1' for diner in meal['diners']) and len(meal['diners']) == 2
    days = sorted(served)
    assert len(days) == 7 and all('Hauptgericht' in served[day]['dinner'][0] for day in days)
    assert len({served[day]['dinner'][0] for day in days}) == 7
    # Lunch reuses the previous dinner, so every dish is cooked once.
    assert [served[day]['lunch'] for day in days[1:]] == [served[day]['dinner'] for day in days[:-1]]
    assert Counter(slot for day in days for slot in served[day])['breakfast'] == 2
    # Four portions of mains every day.
    assert sum(Decimal(diner['portions']) for meal in plan['meals'] if meal['slot'] in ('lunch', 'dinner') for diner in meal['diners']) == 28
    shared = a.get(f'{root}/plans/{plan["id"]}/shared-parts').json()
    assert [part['name'] for part in shared][-1] in ('reis kochen', 'zwiebeln würfeln')
    confirmed = a.post(f'{root}/plans/{plan["id"]}/confirm', json={'expected_revision': plan['revision']})
    assert confirmed.status_code == 200, confirmed.text
    shopping = a.post(f'{root}/plans/{plan["id"]}/shopping/recalculate', json={'expected_revision': confirmed.json()['revision'], 'expected_list_revision': 0})
    assert shopping.status_code == 200, shopping.text
    items = [item for section in shopping.json()['sections'] for item in section['items']]
    assert shopping.json()['conflicts'] == []
    lentils = [item for item in items if item['label'] == 'Testlinse']
    # 250 g per recipe, scaled by portions/base: 28/4 mains, 4/8 breakfasts, 6/8 snack and 4/8 dessert.
    assert len(lentils) == 1 and Decimal(lentils[0]['gross_qty']) == Decimal('250')*(Decimal(7)+Decimal('0.5')+Decimal('0.75')+Decimal('0.5'))
    assert 'Salz' not in [item['label'] for item in items]


def test_missing_winners_are_reported_not_invented(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    send(a, ids['x'], book('book:m:1', 'Einziges Gericht', servings={'amount': 4, 'basis': 'stated'}))
    record = a.post(root+'/rounds', json={'week_start': WEEK, 'membership_ids': [str(ids['ax'])], 'recipe_ids': [deck(a, root)[0]['recipes'][0]['id']]}).json()
    a.put(f'{root}/rounds/{record["id"]}/votes/{record["recipes"][0]["id"]}', json={'choice': 'yes'})
    filled = a.post(f'{root}/rounds/{record["id"]}/plan').json()
    assert {gap['dish_type']: gap['missing'] for gap in filled['gaps']} == {'main': 5, 'breakfast': 2, 'snack': 1, 'dessert': 1}
    assert len(filled['plan']['productions']) == 1


def test_recent_and_jointly_rejected_dishes_make_room(imports_api):
    _, _, ids, app, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    library(a, ids['x'], mains=28, others=0)
    first = {recipe['id'] for recipe in deck(a, root)[0]['recipes']}
    record = start(a, ids, root, [{'recipes': [{'id': recipe} for recipe in first]}], '2026-12-28')
    for voter in (a, client(app, 'b')):
        assert {recipe['id'] for recipe in deck(a, root)[0]['recipes']} == first  # unfinished votes change nothing
        for recipe in first:
            voter.put(f'{root}/rounds/{record["id"]}/votes/{recipe}', json={'choice': 'no'})
    assert not first & {recipe['id'] for recipe in deck(a, root)[0]['recipes']}

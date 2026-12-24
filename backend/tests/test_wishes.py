"""Asking for a dish by name instead of waiting for its card."""
from conftest import migrate
from test_accounts import client
from test_imports import imports_api  # noqa: F401
from test_recipe_agent import book, send
from test_week_flow import WEEK, begin, library, save_needs, swipe, week


def recipe(api, root, title):
    return next(item['id'] for item in api.get(root+'/recipes', params={'q': title}).json()['items'] if item['title'] == title)


def wish(api, root, title, start=WEEK):
    return api.post(root+'/rounds/wishes', json={'week_start': start, 'recipe_id': recipe(api, root, title)})


def pair(imports_api):
    _, _, ids, app, a = imports_api
    library(a, ids['x'])
    return a, client(app, 'b'), f'/api/v1/households/{ids["x"]}', app


def test_a_wish_starts_the_vote_and_is_the_next_card_of_the_others(imports_api):
    a, b, root, _ = pair(imports_api)
    view = wish(a, root, 'Hauptgericht 07')
    assert view.status_code == 200, view.text
    view = view.json()
    assert [(item['recipe']['title'], item['choice']) for item in view['own_choices']] == [('Hauptgericht 07', 'favorite')]
    path = f'{root}/rounds/{view["id"]}'
    # An ordinary like that arrives later does not overtake it, and nobody learns that it was a wish.
    other = view['queue'][0]['recipe']['id']
    a.put(f'{path}/votes/{other}', json={'choice': 'favorite'})
    theirs = b.get(path)
    assert [card['recipe']['title'] for card in theirs.json()['queue']][0] == 'Hauptgericht 07' and 'wish' not in theirs.text
    # The dish was dealt once, also when somebody asks again.
    assert wish(a, root, 'Hauptgericht 07').json()['revision'] == a.get(path).json()['revision']
    assert len(a.get(path+'/results').json()['items']) == len({item['recipe_id'] for item in a.get(path+'/results').json()['items']})


def test_a_wish_is_asked_and_planned_even_when_the_week_is_covered(imports_api):
    a, b, root, _ = pair(imports_api)
    assert save_needs(a, root, mains=1, breakfasts=0, snacks=0, desserts=0).status_code == 200
    path = begin(a, root)
    swipe(a, path, lambda card: 'favorite')
    swipe(b, path, lambda card: 'favorite')
    assert a.get(path).json()['status'] == 'ready'
    taken = {card['title'] for group in a.get(path).json()['groups'] for card in group['found']}
    title = next(f'Hauptgericht {index:02}' for index in range(20) if f'Hauptgericht {index:02}' not in taken)
    assert wish(a, root, title).json()['status'] == 'waiting'
    # Dessert is not part of the normal week, but somebody wants one.
    assert wish(b, root, 'dessert 2').json()['queue'][0]['recipe']['title'] == title
    assert [card['recipe']['title'] for card in swipe(b, path, lambda card: 'maybe')] == [title]
    assert [card['recipe']['title'] for card in swipe(a, path)] == ['dessert 2']
    done = a.get(path).json()
    assert done['status'] == 'ready' and {group['dish_type']: group['needed'] for group in done['groups']}['dessert'] == 1
    plan = a.post(path+'/plan')
    assert plan.status_code == 201, plan.text
    meals = {meal['title'] for meal in plan.json()['plan']['meals']}
    # Only one main fits, and the agreed wish beats better liked cards.
    assert meals == {title, 'dessert 2'}


def test_a_refused_or_withdrawn_wish_leaves_no_trace(imports_api):
    a, b, root, _ = pair(imports_api)
    path = f'{root}/rounds/'+wish(a, root, 'Hauptgericht 03').json()['id']
    card = recipe(a, root, 'Hauptgericht 03')
    assert a.delete(f'{path}/votes/{card}').status_code == 204
    assert b.get(path).json()['own_choices'] == []
    wish(a, root, 'Hauptgericht 03')
    b.put(f'{path}/votes/{card}', json={'choice': 'no'})
    mine = a.get(path).json()
    assert card not in [item['recipe']['id'] for item in mine['queue']] and all(card != item['id'] for group in mine['groups'] for item in group['found'])
    assert next(item['status'] for item in a.get(path+'/results').json()['items'] if item['recipe_id'] == card) is None


def test_a_withdrawn_wish_bothers_nobody_in_a_covered_week(imports_api):
    a, b, root, _ = pair(imports_api)
    assert save_needs(a, root, mains=0, breakfasts=0, snacks=0, desserts=0).status_code == 200
    path = f'{root}/rounds/'+wish(a, root, 'Hauptgericht 03').json()['id']
    assert len(b.get(path).json()['queue']) == 1
    assert a.delete(f'{path}/votes/{recipe(a, root, "Hauptgericht 03")}').status_code == 204
    assert a.get(path).json()['queue'] == b.get(path).json()['queue'] == []


def test_what_cannot_be_wished(imports_api):
    a, _, root, app = pair(imports_api)
    codes = {title: wish(a, root, title).json()['error']['code'] for title in ('sauce 1', 'Ohne Portionen')}
    assert codes == {'sauce 1': 'RECIPE_NOT_PLANNABLE', 'Ohne Portionen': 'SERVINGS_REQUIRED'}
    # A refused wish never starts a vote.
    assert week(a, root)['round'] is None
    assert wish(a, root, 'Hauptgericht 01', '2027-01-05').status_code == 422
    assert client(app, 'c').post(root+'/rounds/wishes', json={'week_start': WEEK, 'recipe_id': recipe(a, root, 'Hauptgericht 01')}).status_code == 404
    path = begin(a, root)
    assert a.patch(path, json={'expected_revision': 1, 'membership_ids': [str(imports_api[2]['bx'])]}).status_code == 200
    assert wish(a, root, 'Hauptgericht 01').json()['error']['code'] == 'VOTER_REQUIRED'


def test_a_confirmed_week_takes_no_wishes(imports_api):
    a, b, root, _ = pair(imports_api)
    path = begin(a, root)
    while a.get(path).json()['status'] == 'vote' or b.get(path).json()['status'] == 'vote':
        swipe(a, path), swipe(b, path)
    plan = a.post(path+'/plan').json()['plan']
    assert wish(a, root, 'Hauptgericht 01').status_code == 200
    assert a.post(f'{root}/plans/{plan["id"]}/confirm', json={'expected_revision': plan['revision']}).status_code == 200
    assert wish(a, root, 'Hauptgericht 02').json()['error']['code'] == 'WEEK_CONFIRMED'


def test_an_empty_normal_week_still_takes_a_wish(imports_api):
    a, _, root, _ = pair(imports_api)
    assert save_needs(a, root, mains=0, breakfasts=0, snacks=0, desserts=0).status_code == 200
    assert wish(a, root, 'breakfast 1').json()['own_choices'][0]['dish_type'] == 'breakfast'


def test_migration_0028_can_be_taken_back(imports_api):
    settings = imports_api[0]
    a, _, root, _ = pair(imports_api)
    path = f'{root}/rounds/'+wish(a, root, 'Hauptgericht 03').json()['id']
    migrate(settings, '0027', 'downgrade')
    migrate(settings)
    assert a.get(path).json()['own_choices'][0]['recipe']['title'] == 'Hauptgericht 03'

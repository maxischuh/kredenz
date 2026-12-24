"""Finding recipes by words, type, cuisine and time, and choosing a cuisine."""
import pytest

from app.modules.recipes.cuisine import CUISINES, LABELS, of_label, suggest
from app.modules.recipes.schemas import Cuisine
from app.modules.recipes.search import _contains, _plain, fold
from test_accounts import client
from test_imports import imports_api  # noqa: F401
from test_recipe_agent import book, ingredient, send


@pytest.mark.parametrize(('title', 'categories', 'ingredients', 'expected'), [
    ('Rotes Thai-Curry', (), '', 'asian'), ('Hähnchencurry', (), '', 'indian'), ('Currywurst', (), '', 'european'),
    ('Pasta mit Salbei', (), '', 'italian'), ('Pasta mit Salbei', ('Griechisch',), '', 'mediterranean'), ('Tacos mit Bohnen', (), '', 'mexican'),
    ('Shakshuka', (), '', 'middle_eastern'), ('Käsespätzle', (), '', 'european'), ('Cheeseburger', (), '', 'american'),
    ('Tofu aus der Pfanne', (), '2 EL Sojasauce\n1 TL Sesamöl', 'asian'), ('Tofu aus der Pfanne', (), '2 EL Sojasauce\n1 EL Sojasauce', None),
    ('Gemüse', (), '1 EL Sojasauce\n1 TL Sesamöl\n1 TL Garam Masala\n1 TL Kurkuma', None), ('Linsensuppe', (), '200 g Linsen', None)])
def test_a_cuisine_is_suggested_only_with_a_clear_sign(title, categories, ingredients, expected):
    assert suggest(title, categories, ingredients) == expected


def test_labels_belong_to_exactly_one_group():
    assert set(LABELS) == set(CUISINES) == set(Cuisine.__args__)
    words = [word for labels in LABELS.values() for word in labels.split()]
    assert len(words) == len(set(words))
    assert [of_label(label) for label in ('Thailändisch', 'Italian cuisine', 'asian', 'Französisch, vegetarisch', 'Test', '', None)] == ['asian', 'italian', 'asian', 'european', None, None, None]


def test_words_are_found_without_accents_and_short_ones_only_at_the_start():
    for query in ('käse', 'kase', 'Kaese', 'KÄSE'):
        assert _contains(_plain(query), fold('Bergkäse mit Crème'))
    assert _contains('creme', fold('Bergkäse mit Crème')) and _contains(_plain('Süß'), fold('süss'))
    assert _contains('ei', fold('2 Eier')) and not _contains('ei', fold('Reis, fein'))


def titles(api, path, **params):
    response = api.get(path, params=params)
    assert response.status_code == 200, response.text
    assert response.json()['total'] == len(response.json()['items'])
    return [item['title'] for item in response.json()['items']]


def shelf(api, household):
    def new(minutes):
        return {'source': 'Testbuch', 'instructions': ['Kochen.'], 'total_min': minutes}
    assert send(api, household,
        book('book:s:1', 'Linsencurry', cuisine='Indisch', new=new(35)),
        book('book:s:2', 'Bauerneintopf', cuisine=None, new=new(90), ingredients=[ingredient('250 g rote Linsen', name='Rote Linsen', amount=250)]),
        book('book:s:3', 'Gebratene Nudeln', cuisine='Chinesisch', new=new(20), ingredients=[ingredient('250 g Nudeln', name='Nudeln', amount=250)]),
        book('book:s:4', 'Mochi', cuisine='Japanisch', dish_types=['dessert'], new=new(None), ingredients=[ingredient('200 g Reismehl', name='Reismehl', amount=200)])).json()['created'] == 4


def test_the_library_is_searched_by_title_first_and_then_by_ingredient(imports_api):
    _, _, ids, app, a = imports_api
    shelf(a, ids['x'])
    path = f'/api/v1/households/{ids["x"]}/recipes'
    # "Bauerneintopf" comes first by name, but only contains lentils.
    assert titles(a, path, q='linsen') == ['Linsencurry', 'Bauerneintopf']
    assert titles(a, path, q='linsen rote') == ['Bauerneintopf']
    assert titles(a, path, q='asiatisch') == titles(a, path, cuisine='asian') == ['Gebratene Nudeln', 'Mochi']
    assert titles(a, path, cuisine='asian', dish_type='main') == titles(a, path, q='nudeln', max_min=20) == ['Gebratene Nudeln']
    # An unknown duration is never promised to be quick.
    assert titles(a, path, max_min=60) == ['Gebratene Nudeln', 'Linsencurry']
    assert titles(a, path, q='pizza') == [] and len(titles(a, path, q='  ')) == 4
    first = a.get(path, params={'q': 'linsen', 'limit': 1}).json()
    second = a.get(path, params={'q': 'linsen', 'limit': 1, 'cursor': first['next_cursor']}).json()
    assert [item['title'] for item in first['items']+second['items']] == ['Linsencurry', 'Bauerneintopf'] and second['next_cursor'] is None
    assert a.get(path, params={'cuisine': 'martian'}).status_code == a.get(path, params={'max_min': 0}).status_code == a.get(path, params={'q': 'x'*101}).status_code == 422
    assert client(app, 'c').get(path, params={'q': 'linsen'}).status_code == 404


def test_a_persons_cuisine_survives_everything_else(imports_api):
    _, _, ids, _, a = imports_api
    shelf(a, ids['x'])
    root = f'/api/v1/households/{ids["x"]}'
    def fact(title):
        return next(item for item in a.get(root+'/recipe-facts').json() if item['title'] == title)
    curry = fact('Linsencurry')
    assert (curry['cuisine'], curry['cuisine_origin']) == ('indian', 'agent') and fact('Bauerneintopf')['cuisine_origin'] == 'suggested'
    path = f'{root}/recipes/{curry["recipe_id"]}/facts'
    body = {'dish_types': ['main'], 'treat': False}
    # Saving only the type says nothing about the cuisine.
    saved = a.put(path, json={**body, 'expected_revision': curry['revision']}).json()
    assert (saved['type_origin'], saved['cuisine'], saved['cuisine_origin']) == ('user', 'indian', 'agent')
    saved = a.put(path, json={**body, 'expected_revision': saved['revision'], 'cuisine': 'asian'}).json()
    assert (saved['cuisine'], saved['cuisine_origin']) == ('asian', 'user')
    assert send(a, ids['x'], book('book:s:1', 'Linsencurry', cuisine='Italienisch')).json()['updated'] == 1
    assert fact('Linsencurry')['cuisine'] == 'asian'
    saved = a.put(path, json={**body, 'expected_revision': fact('Linsencurry')['revision'], 'cuisine': 'none'}).json()
    assert (saved['cuisine'], saved['cuisine_origin']) == (None, 'user')
    assert a.put(path, json={**body, 'expected_revision': saved['revision'], 'cuisine': 'martian'}).status_code == 422
    assert a.get(f'{root}/recipes/{curry["recipe_id"]}').json()['cuisine'] is None

"""Agent recipe files: enrich known recipes, create cookbook recipes and keep human decisions."""
import json
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.modules.imports.recipe_format import RecipeEntry, read_entries
from app.modules.recipes.facts import suggest_type
from test_accounts import client
from test_import_parser import FIXTURE, archive
from test_imports import imports_api, upload  # noqa: F401

SOURCE = json.loads(FIXTURE.read_bytes())
LINES = [line for line in SOURCE['ingredients'].splitlines() if line.strip() and not line.startswith('#')]


def ingredient(line, name='Testlinse', amount=200, unit='g', section='dry_goods', **fields):
    return {'line': line, 'name': name, 'amount': amount, 'unit': unit, 'section': section, 'certain': True, **fields}


def entry(**fields):
    return {'id': SOURCE['id'], 'title': SOURCE['title'], 'dish_types': ['main'], 'treat': False, 'good_leftover': True, 'cuisine': 'Test',
            'servings': {'amount': 3, 'basis': 'estimated'}, 'active_min': 12, 'ingredients': [ingredient(line, f'Testware {index}') for index, line in enumerate(LINES)],
            'parts': ['zwiebeln würfeln'], 'questions': [], **fields}


def book(key='book:test:1:suppe', title='Testsuppe', **fields):
    return entry(**{'id': key, 'title': title, 'ingredients': [ingredient('250 g Testlinsen', amount=250), ingredient('Salz', 'Salz', None, None, to_taste=True)],
                    'new': {'source': 'Testkochbuch, S. 1', 'instructions': ['Linsen kochen.', 'Würzen.'], 'total_min': 25}, **fields})


def send(api, household, *recipes, name='kredenz-recipes.json'):
    return upload(api, household, json.dumps({'format': 'kredenz-recipes', 'version': 1, 'recipes': recipes}), name)


def test_files_in_the_former_format_stay_readable():
    former = json.dumps({'format': 'mise-recipes', 'version': 1, 'recipes': [{'id': 'x'}]})
    current = json.dumps({'format': 'kredenz-recipes', 'version': 1, 'recipes': [{'id': 'x'}]})
    assert read_entries(former.encode()) == read_entries(current.encode())


@pytest.mark.parametrize(('title', 'expected'), [
    ('Pasta mit Tomatensauce', 'main'), ('Schnelle Tomatensauce', 'sauce'), ('Käsekuchen', 'dessert'), ('Zwiebelkuchen', 'main'), ('Reis mit Fleisch', 'main'),
    ('Eis am Stiel', 'dessert'), ('Overnight Oats', 'breakfast'), ('Energy Balls', 'snack'), ('Naan Brot', 'side'), ('Kaffee-Shake', 'drink'), ('Butter Chicken', 'main'), ('Lamm und Süßkartoffelstampf', 'main'), ('Tortellini in Soße, so cremig', 'main'), ('Unbekanntes Gericht', 'main')])
def test_title_suggestions(title, expected):
    assert suggest_type(title) == expected


def test_explicit_source_category_beats_the_title():
    assert suggest_type('Omas Bestes', ['KW 49', 'Dessert']) == 'dessert'


@pytest.mark.parametrize('change', [
    {'dish_types': []}, {'dish_types': ['cake']}, {'servings': {'amount': 0, 'basis': 'stated'}}, {'unexpected': 1},
    {'ingredients': [{'line': 'x', 'certain': True}]}, {'ingredients': [ingredient('x', unit=None)]}, {'ingredients': [ingredient('# Kopf')]}])
def test_format_rejects_ambiguous_entries(change):
    with pytest.raises(ValidationError):
        RecipeEntry.model_validate(entry(**change))


def test_enriches_a_mela_recipe_without_changing_its_source(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    upload(a, ids['x'], FIXTURE.read_bytes())
    before = a.get(root+'/recipes').json()['items'][0]
    assert before['dish_types'] == ['main'] and before['type_origin'] == 'suggested' and before['active_min'] is None
    report = send(a, ids['x'], entry())
    assert report.status_code == 201 and report.json()['updated'] == 1 and report.json()['errors'] == [], report.text
    detail = a.get(root+'/recipes/'+before['id']).json()
    assert detail['type_origin'] == 'agent' and detail['active_min'] == 12
    # The source already states four servings; an estimate never replaces it.
    assert detail['servings'] == '4' and detail['servings_estimated'] is False
    assert [line for group in detail['ingredients'] for line in group['lines'] if line.strip()] == LINES
    purchases = a.get(f'{root}/recipes/{before["id"]}/purchases')
    assert purchases.status_code == 200, purchases.text
    assert all(line['confirmed'] and line['quantity'] == '200' for line in purchases.json()['lines'])
    assert send(a, ids['x'], entry()).json()['unchanged'] == 1


def test_corrected_titles_survive_mela_updates_until_mela_renames(imports_api):
    _, _, ids, _, a = imports_api
    root, noisy = f'/api/v1/households/{ids["x"]}', {**SOURCE, 'title': 'Linsen | Rezept | Testseite'}
    upload(a, ids['x'], json.dumps(noisy))
    send(a, ids['x'], entry(title='Linsentopf'))
    card = a.get(root+'/recipes').json()['items'][0]
    assert card['title'] == 'Linsentopf'
    assert a.get(root+'/recipes/'+card['id']).json()['source_title'] == noisy['title']
    upload(a, ids['x'], json.dumps({**noisy, 'notes': 'Changed synthetic note'}))
    assert a.get(root+'/recipes').json()['items'][0]['title'] == 'Linsentopf'
    upload(a, ids['x'], json.dumps({**noisy, 'title': 'Umbenannt'}))
    detail = a.get(root+'/recipes/'+card['id']).json()
    assert detail['title'] == 'Umbenannt' and detail['source_title'] is None


def test_a_person_wins_over_later_agent_files(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    upload(a, ids['x'], FIXTURE.read_bytes())
    send(a, ids['x'], entry())
    recipe = a.get(root+'/recipe-facts').json()[0]
    path = f'{root}/recipes/{recipe["recipe_id"]}'
    saved = a.put(path+'/facts', json={'expected_revision': recipe['revision'], 'dish_types': ['snack'], 'treat': True})
    assert saved.status_code == 200 and saved.json()['type_origin'] == 'user'
    assert a.put(path+'/facts', json={'expected_revision': recipe['revision'], 'dish_types': ['main'], 'treat': False}).status_code == 409
    line = a.get(path+'/purchases').json()['lines'][0]
    corrected = a.put(f'{root}/recipe-ingredients/{line["id"]}/purchase', json={'expected_revision': line['revision'], 'ingredient_id': line['ingredient_id'], 'quantity': '999', 'unit': 'g', 'confirmed': True})
    assert corrected.status_code == 200, corrected.text
    changed = entry(active_min=30, ingredients=[ingredient(text, f'Testware {index}', 5) for index, text in enumerate(LINES)])
    assert send(a, ids['x'], changed).json()['updated'] == 1
    card = a.get(path).json()
    assert card['dish_types'] == ['snack'] and card['treat'] is True and card['active_min'] == 30
    assert [item['quantity'] for item in a.get(path+'/purchases').json()['lines']] == ['999', *['5']*(len(LINES)-1)]


def test_estimated_servings_fill_a_gap_until_a_person_corrects_them(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    upload(a, ids['x'], json.dumps({**SOURCE, 'yield': ''}))
    assert a.get(root+'/recipe-facts').json()[0]['servings_known'] is False
    send(a, ids['x'], entry())
    card = a.get(root+'/recipes').json()['items'][0]
    assert card['servings'] == '3' and card['servings_estimated'] is True
    fixed = a.patch(root+'/recipes/'+card['id'], json={'expected_revision': card['revision'], 'overrides': {'servings': '5'}}).json()
    assert fixed['servings'] == '5' and fixed['servings_estimated'] is False
    send(a, ids['x'], entry(servings={'amount': 2, 'basis': 'estimated'}))
    assert a.get(root+'/recipes').json()['items'][0]['servings'] == '5'


def test_cookbook_recipes_are_created_updated_and_share_ingredients(imports_api):
    _, _, ids, app, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    uncertain = [ingredient('250 g Testlinsen', amount=250), {'line': 'etwas Joghurt', 'name': 'Joghurt', 'section': 'refrigerated', 'certain': False, 'group': 'Zum Servieren'}]
    report = send(a, ids['x'], book(servings={'amount': 4, 'basis': 'stated'}), book('book:test:2:eintopf', 'Testeintopf', ingredients=uncertain), entry(id='missing-in-mela'))
    assert report.status_code == 201, report.text
    result = report.json()
    assert (result['created'], result['failed']) == (2, 1)
    assert {(item['entry_index'], item['code']) for item in result['errors']} == {(2, 'INGREDIENTS_NEED_REVIEW'), (3, 'UNKNOWN_RECIPE')}
    items = {item['title']: item for item in a.get(root+'/recipes').json()['items']}
    assert items['Testsuppe']['servings'] == '4' and items['Testsuppe']['total_min'] == 25 and items['Testsuppe']['servings_estimated'] is False
    detail = a.get(root+'/recipes/'+items['Testeintopf']['id']).json()
    assert detail['source_label'] == 'Testkochbuch, S. 1' and detail['source_url'] is None and 'INVALID_SOURCE_URL' not in detail['warnings']
    assert detail['ingredients'][-1] == {'title': 'Zum Servieren', 'lines': ['etwas Joghurt']}
    lines = [a.get(f'{root}/recipes/{items[title]["id"]}/purchases').json()['lines'] for title in ('Testsuppe', 'Testeintopf')]
    assert lines[0][0]['ingredient_id'] == lines[1][0]['ingredient_id']
    assert lines[0][1]['confirmed'] and lines[0][1]['quantity'] == '0'
    assert not lines[1][1]['confirmed'] and lines[1][1]['ingredient_name'] == 'Joghurt'
    updated = send(a, ids['x'], book(title='Testsuppe neu', servings={'amount': 4, 'basis': 'stated'})).json()
    assert updated['updated'] == 1 and updated['created'] == 0
    assert client(app, 'c').get(root+'/recipe-facts').status_code == 404


def product(name, **fields):
    return {'name': name, 'kcal': 300, 'protein_g': 20, 'fibre_g': 10, 'carbs_g': 40, 'fat_g': 2, **fields}


def send_products(api, household, recipes, products):
    return upload(api, household, json.dumps({'format': 'kredenz-recipes', 'version': 1, 'recipes': recipes, 'products': products}), 'kredenz-recipes.json')


def test_product_estimates_give_marked_nutrition(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    stew = book(servings={'amount': 4, 'basis': 'stated'}, ingredients=[
        ingredient('2 Testdosen', 'Testbohnen', 800), ingredient('2 Testeier', 'Testei', 2, 'count'),
        ingredient('500 ml Testfett', 'Testfett', 500, 'ml', eaten_g=40), ingredient('Salz', 'Salz', None, None, to_taste=True)])
    # Without estimates nothing is invented.
    send(a, ids['x'], stew)
    card = a.get(root+'/recipes').json()['items'][0]
    assert card['nutrition']['status'] == 'unknown' and card['nutrition']['estimated'] is False
    products = [product('Testbohnen', edible=0.5), product('Testei', piece_g=50), product('Testfett', kcal=900, protein_g=0, ml_g=0.9)]
    assert send_products(a, ids['x'], [stew], products).json()['updated'] == 1
    values = a.get(root+'/recipes').json()['items'][0]['nutrition']
    # 400 g beans and 100 g egg at 300 kcal, 40 g fat at 900 kcal, for four portions.
    assert values['kcal'] == '465' and values['protein_g'] == '25' and values['estimated'] is True and values['status'] == 'complete'
    assert values['protein_score_display'] == '0.54'
    assert send_products(a, ids['x'], [stew], products).json()['unchanged'] == 1
    # A later recipe file without estimates keeps them and reuses known products.
    other = book('book:test:2:eintopf', 'Testeintopf', servings={'amount': 1, 'basis': 'stated'}, ingredients=[ingredient('100 g Testbohnen', 'Testbohnen', 100)])
    send(a, ids['x'], other)
    cards = {item['title']: item['nutrition'] for item in a.get(root+'/recipes').json()['items']}
    assert cards['Testeintopf']['kcal'] == '150' and cards['Testsuppe']['kcal'] == '465'


def test_a_persons_mapping_is_never_replaced_by_an_estimate(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    stew = book(servings={'amount': 1, 'basis': 'stated'}, ingredients=[ingredient('100 g Testbohnen', 'Testbohnen', 100)])
    send_products(a, ids['x'], [stew], [product('Testbohnen')])
    path = root+'/recipes/'+a.get(root+'/recipes').json()['items'][0]['id']
    line = a.get(path+'/nutrition').json()['ingredients'][0]
    assert line['profile_source'] == 'estimate' and line['edible_g'] == '100'
    custom = {'name': 'Testbohnen', 'source': 'label', 'source_label': 'Testpackung', 'basis_g': '100',
              'kcal': '80', 'protein_g': '5', 'fibre_g': '4', 'carbs_g': '10', 'fat_g': '1'}
    saved = a.put(f'{root}/recipe-ingredients/{line["id"]}', json={'expected_revision': line['revision'], 'custom_profile': custom, 'state': 'as_sold', 'edible_g': '60', 'confirmed': True})
    assert saved.status_code == 200, saved.text
    send_products(a, ids['x'], [{**stew, 'title': 'Testsuppe neu'}], [product('Testbohnen', kcal=999)])
    values = a.get(root+'/recipes').json()['items'][0]['nutrition']
    assert values['kcal'] == '48' and values['estimated'] is False


def test_printed_values_are_not_disputed_by_estimates(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    stew = book(servings={'amount': 1, 'basis': 'stated'}, ingredients=[ingredient('100 g Testbohnen', 'Testbohnen', 100)])
    stew['new']['nutrition'] = 'pro Portion: 520 kcal, 31 g Eiweiß, 12 g KH, 9 g Fett, 4 g Ballaststoffe'
    send_products(a, ids['x'], [stew], [product('Testbohnen')])
    values = a.get(root+'/recipes').json()['items'][0]['nutrition']
    # A source that states its values keeps them; a differing estimate raises no conflict.
    assert values['kcal'] == '520' and values['protein_g'] == '31' and values['carbs_g'] == '12' and values['fat_g'] == '9'
    assert values['status'] == 'complete' and values['estimated'] is False


def test_file_errors_and_duplicate_ids(imports_api):
    _, _, ids, _, a = imports_api
    assert upload(a, ids['x'], '{broken', 'kredenz-recipes.json').json()['error']['code'] == 'INVALID_JSON'
    assert upload(a, ids['x'], '{"recipes":[]}', 'kredenz-recipes.json').json()['error']['code'] == 'INVALID_RECIPE_FILE'
    report = send(a, ids['x'], book(), book(), {'id': 'x'}).json()
    assert [item['code'] for item in report['errors']] == ['CONFLICTING_SOURCE_ID', 'CONFLICTING_SOURCE_ID', 'INVALID_RECIPE_ENTRY']


def test_library_filters_by_type(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    upload(a, ids['x'], FIXTURE.read_bytes())
    upload(a, ids['x'], json.dumps({**SOURCE, 'id': 'cake', 'title': 'Testkuchen'}))
    desserts = a.get(root+'/recipes?dish_type=dessert').json()
    assert [item['title'] for item in desserts['items']] == ['Testkuchen'] and desserts['total'] == 1
    assert [item['title'] for item in a.get(root+'/recipes?dish_type=main').json()['items']] == [SOURCE['title']]
    assert a.get(root+'/recipes?dish_type=cake').status_code == 422


def test_command_line_round_trip(tmp_path):
    export = tmp_path/'export.melarecipes'
    export.write_bytes(archive([('one.melarecipe', FIXTURE.read_bytes())]).getvalue())
    work = tmp_path/'work'

    def run(*arguments):
        return subprocess.run([sys.executable, '-m', 'app.modules.imports.recipe_tool', *map(str, arguments)], cwd=Path(__file__).parents[1], capture_output=True, text=True)
    assert run('prepare', export, work).returncode == 0
    prepared = json.loads((work/'input/batch-001.json').read_text())['recipes'][0]
    assert prepared['ingredient_lines'] == LINES and 'images' not in prepared
    assert run('prepare', export, work).returncode == 1
    answer = work/'output/batch-001.json'

    def write(*recipes):
        answer.write_text(json.dumps({'format': 'kredenz-recipes', 'version': 1, 'recipes': recipes}))
    write(entry(ingredients=[ingredient('200 g etwas anderes')]))
    wrong = run('check', work)
    assert wrong.returncode == 1 and 'does not match the source exactly' in wrong.stdout and not (work/'kredenz-recipes.json').exists()
    write(entry(ingredients=[ingredient(line) for line in LINES[:-1]]+[ingredient(LINES[-1], 'Andere Testware')]), book(ingredients=[ingredient('1,5 kg Testlinsen', amount=150)]))
    right = run('check', work)
    assert "'1,5 kg Testlinsen' was recorded as 150 g" in right.stdout
    assert right.returncode == 0, right.stdout+right.stderr
    assert len(json.loads((work/'kredenz-recipes.json').read_text())['recipes']) == 2


@pytest.mark.parametrize('language', ['de', 'en'])
def test_example_files_import_without_errors(imports_api, language):
    _, _, ids, _, user = imports_api
    data = (Path(__file__).parents[2]/f'examples/recipes.{language}.json').read_bytes()
    report = upload(user, ids['x'], data, 'recipes.json').json()
    assert (report['created'], report['failed']) == (6, 0)
    assert {error['code'] for error in report['errors']} == {'INGREDIENTS_NEED_REVIEW'}
    assert upload(user, ids['x'], data, 'recipes.json').json()['unchanged'] == 6

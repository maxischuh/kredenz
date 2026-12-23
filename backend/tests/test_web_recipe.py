import json

import pytest

from app.modules.imports.parser import ImportFailure, parse_recipe
from app.modules.imports.web_recipe import address_key, clean_address, read_page

URL = 'https://recipes.example/lentils?utm_source=mail&id=7#comments'
RECIPE = {
    '@type': 'Recipe', 'name': 'Linsen &amp; Reis', 'description': '<p>Schnell &uuml;ber Nacht</p>',
    'image': ['/photo.jpg', {'@type': 'ImageObject', 'url': 'https://cdn.example/large.jpg'}],
    'recipeCategory': 'Hauptgericht, Eintopf', 'recipeYield': ['4', '4 Portionen'],
    'prepTime': 'PT10M', 'cookTime': 'P0DT1H20M', 'totalTime': 'PT1H30M0S',
    'recipeIngredient': ['200 g  rote Linsen', '<b>600 ml</b> Wasser', ''],
    'recipeInstructions': [
        {'@type': 'HowToSection', 'name': 'Linsen', 'itemListElement': [{'@type': 'HowToStep', 'name': 'Kurzform', 'text': 'Linsen absp&uuml;len.'}]},
        {'@type': 'HowToStep', 'text': '# Garen &lt;b&gt;und&lt;/b&gt; servieren.'}],
    'nutrition': {'@type': 'NutritionInformation', 'calories': '450 kcal', 'proteinContent': '22,5 g', 'fiberContent': '9 g', 'sugarContent': '3 g'},
}


def page(data, language='de', before=''):
    return f'<!doctype html><html lang="{language}"><head>{before}<script type="application/ld+json">{data}</script></head><body><h1>Seite</h1></body></html>'.encode()


def read(node, **options):
    raw, photos = read_page(page(json.dumps(node), **options), 'text/html; charset=utf-8', URL)
    return raw, photos


def test_json_ld_becomes_mela_source_fields():
    raw, photos = read({'@context': 'https://schema.org', '@graph': [{'@type': 'WebPage'}, RECIPE]})
    assert raw == {
        'id': 'recipes.example/lentils?id=7', 'title': 'Linsen & Reis', 'text': 'Schnell über Nacht', 'categories': ['Hauptgericht', 'Eintopf'],
        'yield': '4 Portionen', 'prepTime': '10 min', 'cookTime': '80 min', 'totalTime': '90 min',
        'ingredients': '200 g rote Linsen\n600 ml Wasser', 'instructions': '# Linsen\nLinsen abspülen.\nGaren und servieren.',
        'nutrition': 'Pro Portion: 450 kcal, 22,5 g Protein, 9 g Ballaststoffe', 'link': 'https://recipes.example/lentils?id=7'}
    assert photos == ['https://recipes.example/photo.jpg', 'https://cdn.example/large.jpg']
    parsed = parse_recipe(json.dumps(raw).encode())
    assert (parsed.servings, parsed.prep_min, parsed.cook_min, parsed.total_min, parsed.warnings) == (4, 10, 80, 90, [])


@pytest.mark.parametrize('value,expected', [
    ('4', '4'), (4, '4'), (['12', '12 cookies'], '12 cookies'), (['6', '6 servings'], '6 servings'),
    ({'@type': 'QuantitativeValue', 'value': 3, 'unitText': 'servings'}, '3 servings'), (None, None),
])
def test_yield_never_turns_pieces_into_servings(value, expected):
    assert read({**RECIPE, 'recipeYield': value})[0].get('yield') == expected


@pytest.mark.parametrize('value,expected', [
    ('PT45M', '45 min'), ('P1DT2H', '1560 min'), ('PT0M', None), ('30 minutes', '30 minutes'), ('P0Y0M0DT0H35M0.000S', '35 min'), ('soon', 'soon'), (None, None),
])
def test_durations(value, expected):
    assert read({**RECIPE, 'totalTime': value})[0].get('totalTime') == expected


@pytest.mark.parametrize('value,expected', [
    ({'calories': '1,200 calories', 'fatContent': '1,200 g'}, 'Per serving: 1200 kcal'),
    ({'calories': 380, 'fatContent': '12 grams fat', 'proteinContent': '900 mg'}, 'Per serving: 380 kcal, 12 g fat'),
    ({'calories': '1590 kJ'}, None),
    ({'calories': '1590 kJ (380 kcal)', 'servingSize': '100 g'}, 'Per 100 g: 380 kcal'),
    ('many', None),
])
def test_nutrition_keeps_its_basis_and_drops_unclear_numbers(value, expected):
    assert read({**RECIPE, 'nutrition': value}, language='en-GB')[0].get('nutrition') == expected


def test_instruction_text_with_markup_and_missing_steps():
    assert read({**RECIPE, 'recipeInstructions': '<ol><li>Eins.</li><li>Zwei &lt; drei.</li></ol>'})[0]['instructions'] == 'Eins.\nZwei < drei.'
    assert read({**RECIPE, 'recipeInstructions': 'Eins.\r\n\r\nZwei.'})[0]['instructions'] == 'Eins.\nZwei.'
    assert 'instructions' not in read({**RECIPE, 'recipeInstructions': None})[0]


def test_broken_scripts_comments_and_line_breaks_do_not_hide_the_recipe():
    data = '<!-- ' + json.dumps(RECIPE).replace('Schnell', 'Schnell\n') + '; -->'
    raw, _ = read_page(page(data.replace('; -->', ' -->'), before='<script type="application/ld+json">{broken</script><script>"</p>"</script>'), 'text/html', URL)
    assert raw['text'] == 'Schnell über Nacht'


def test_microdata():
    body = '''<html lang="en"><div itemscope itemtype="http://schema.org/Recipe"><h1 itemprop="name">Lentil <em>soup</em></h1>
      <img itemprop="image" src="soup.jpg"><meta itemprop="recipeYield" content="2 servings"><time itemprop="totalTime" datetime="PT25M">25 min</time>
      <div itemprop="author" itemscope itemtype="http://schema.org/Person"><span itemprop="name">Someone</span></div>
      <ul><li itemprop="recipeIngredient"><span>200 g</span> lentils</li><li itemprop="recipeIngredient">salt</li></ul>
      <div itemprop="recipeInstructions"><p>Rinse.</p><p>Cook.</p></div>
      <div itemprop="nutrition" itemscope itemtype="http://schema.org/NutritionInformation"><span itemprop="calories">300 kcal</span></div></div></html>'''
    raw, photos = read_page(body.encode(), 'text/html', 'https://recipes.example/soup/')
    assert raw == {'id': 'recipes.example/soup', 'title': 'Lentil soup', 'yield': '2 servings', 'totalTime': '25 min', 'ingredients': '200 g lentils\nsalt',
                   'instructions': 'Rinse.\nCook.', 'nutrition': 'Per serving: 300 kcal', 'link': 'https://recipes.example/soup/'}
    assert photos == ['https://recipes.example/soup/soup.jpg']


def test_declared_encodings():
    body = page(json.dumps({**RECIPE, 'name': 'Käse'}, ensure_ascii=False)).decode().encode('iso-8859-1')
    assert read_page(body, 'text/html; charset=ISO-8859-1', URL)[0]['title'] == 'Käse'
    assert read_page(body.replace(b'<head>', b'<head><meta charset="iso-8859-1">'), 'text/html', URL)[0]['title'] == 'Käse'
    assert read_page(page(json.dumps(RECIPE)), 'text/html; charset=nonsense', URL)[0]['title'] == 'Linsen & Reis'


@pytest.mark.parametrize('body', [
    b'', b'<html><h1>Welcome</h1>', page('[' * 100000), page(json.dumps({'@type': 'Article', 'name': 'Tips'})),
    page(json.dumps({'@type': 'Recipe', 'name': 'Teaser without ingredients'})), b'\x89PNG\r\n\x1a\n\x00\x00',
])
def test_pages_without_a_recipe(body):
    with pytest.raises(ImportFailure) as error:
        read_page(body, 'text/html', URL)
    assert error.value.code == 'RECIPE_NOT_FOUND'


def test_text_the_database_cannot_store_is_removed():
    raw, _ = read_page(page('{"@type":"Recipe","name":"A\\u0000\\ud800B","recipeIngredient":["x"]}'), 'text/html', URL)
    assert raw['title'] == 'AB'


def test_one_page_has_one_identity():
    same = {address_key(url) for url in ['https://www.site.example/a/', 'http://site.example/a', 'https://site.example/a?utm_medium=x&fbclid=1#top']}
    assert same == {'site.example/a'}
    assert address_key('https://site.example/recipe?id=1') != address_key('https://site.example/recipe?id=2')
    assert clean_address('https://site.example/a?q=x%20y&gclid=3#top') == 'https://site.example/a?q=x%20y'

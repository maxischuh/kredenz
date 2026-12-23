import base64
from io import BytesIO
import json
from uuid import uuid4

from PIL import Image
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.imports.models import ImportItem, RecipeImport
from app.modules.imports.parser import ImportFailure
from app.modules.imports.web_fetch import Download
from app.modules.recipes.models import Media, Recipe, RecipeVersion
from test_accounts import client
from test_imports import imports_api, upload  # noqa: F401
from test_web_recipe import RECIPE, page

URL = 'https://recipes.example/lentils'


def photo(color='green'):
    result = BytesIO()
    Image.new('RGB', (60, 40), color).save(result, 'PNG')
    return result.getvalue()


@pytest.fixture
def web(imports_api):  # noqa: F811
    settings, engine, ids, app, a = imports_api
    answers = {URL: page(json.dumps(RECIPE)), 'https://recipes.example/photo.jpg': photo()}

    def fake(url, *, image=False):
        answer = answers.get(url)
        if answer is None:
            raise ImportFailure('PAGE_NOT_FOUND')
        return Download(url, 'text/html; charset=utf-8', answer() if callable(answer) else answer)
    app.state.fetch = fake
    return engine, ids, app, a, answers


def add(api, household, url=URL):
    return api.post(f'/api/v1/households/{household}/imports/url', json={'url': url})


def test_a_pasted_address_becomes_a_recipe_with_photo(web):
    engine, ids, app, a, answers = web
    first = add(a, ids['x'])
    assert first.status_code == 201, first.text
    body = first.json()
    assert (body['title'], body['result'], body['warnings']) == ('Linsen & Reis', 'created', [])
    detail = a.get(f'/api/v1/households/{ids["x"]}/recipes/{body["recipe_id"]}').json()
    assert detail['servings'] == '4' and detail['total_min'] == 90 and detail['source_url'] == URL
    assert detail['ingredients'][0]['lines'] == ['200 g rote Linsen', '600 ml Wasser']
    assert [group['title'] for group in detail['instructions']] == ['Linsen']
    assert detail['nutrition']['kcal'] == '450' and detail['nutrition']['protein_g'] == '22.5'
    assert a.get(detail['media'][0]['url']).status_code == 200
    assert add(a, ids['x'], URL).json() == {**body, 'result': 'unchanged'}
    answers[URL] = page(json.dumps({**RECIPE, 'name': 'Linsen mit Reis'}))
    changed = add(a, ids['x']).json()
    assert changed['result'] == 'updated' and changed['recipe_id'] == body['recipe_id'] and changed['title'] == 'Linsen mit Reis'
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Recipe)) == 1
        assert db.scalar(select(func.count()).select_from(RecipeVersion)) == 2
        assert [item.result for item in db.scalars(select(ImportItem).order_by(ImportItem.result))] == ['created', 'unchanged', 'updated']


def test_a_missing_photo_keeps_the_recipe_and_the_earlier_photo(web):
    engine, ids, app, a, answers = web
    working = answers.pop('https://recipes.example/photo.jpg')
    assert add(a, ids['x']).json()['warnings'] == ['PHOTO_UNAVAILABLE']
    answers['https://recipes.example/photo.jpg'] = working
    assert add(a, ids['x']).json()['result'] == 'updated'
    answers['https://recipes.example/photo.jpg'] = b'<html>moved'
    again = add(a, ids['x']).json()
    assert again['result'] == 'unchanged' and again['warnings'] == ['PHOTO_UNAVAILABLE']
    with Session(engine) as db:
        recipe = db.scalar(select(Recipe))
        assert db.scalar(select(func.count()).select_from(Media).where(Media.version_id == recipe.current_version_id)) == 1


def test_a_page_already_imported_from_mela_is_not_added_twice(web):
    engine, ids, app, a, answers = web
    mela = {'id': 'mela-1', 'title': 'Linsen aus Mela', 'link': 'http://www.recipes.example/lentils/?utm_source=x', 'images': [base64.b64encode(photo('red')).decode()]}
    assert upload(a, ids['x'], json.dumps(mela)).json()['created'] == 1
    result = add(a, ids['x']).json()
    assert (result['title'], result['result']) == ('Linsen aus Mela', 'unchanged')
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Recipe)) == 1


def test_unclear_values_are_flagged(web):
    engine, ids, app, a, answers = web
    answers[URL] = page(json.dumps({'@type': 'Recipe', 'name': 'Kekse', 'recipeYield': ['30', '30 Stück'], 'recipeIngredient': ['Mehl']}))
    body = add(a, ids['x']).json()
    assert set(body['warnings']) == {'UNKNOWN_SERVINGS', 'MISSING_INSTRUCTIONS'}
    assert a.get(f'/api/v1/households/{ids["x"]}/recipes/{body["recipe_id"]}').json()['servings'] is None


def test_failures_leave_nothing_behind(web):
    engine, ids, app, a, answers = web
    answers[URL] = b'<html>Overview'
    assert add(a, ids['x']).json()['error']['code'] == 'RECIPE_NOT_FOUND'
    assert add(a, ids['x'], 'https://recipes.example/none').json()['error']['code'] == 'PAGE_NOT_FOUND'
    assert add(a, ids['x'], '').status_code == 422 and add(a, ids['x'], 'https://x.example/' + 'a' * 2000).status_code == 422
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(RecipeImport)) == 0


def test_only_members_can_make_the_server_fetch(web):
    engine, ids, app, a, answers = web
    app.state.fetch = lambda *args, **options: pytest.fail('fetched')
    assert add(TestClient(app, base_url='https://testserver'), ids['x']).status_code == 401
    assert add(client(app, 'c'), ids['x']).status_code == 404
    assert add(a, uuid4()).status_code == 404
    a.headers['x-csrf-token'] = 'wrong'
    assert add(a, ids['x']).status_code == 403


def test_the_household_stays_usable_while_a_page_loads(web):
    engine, ids, app, a, answers = web
    b, recipe = client(app, 'b'), json.dumps({'id': 'other', 'title': 'Anderes'})
    seen = []

    def during():
        # Another member writes, then loses access, before the download is done.
        seen.append(upload(b, ids['x'], recipe).status_code)
        seen.append(b.delete(f'/api/v1/admin/households/{ids["x"]}/members/{ids["ax"]}').status_code)
        return page(json.dumps(RECIPE))
    answers[URL] = during
    assert add(a, ids['x']).status_code == 404
    assert seen == [201, 204]
    with Session(engine) as db:
        assert [row.source_key for row in db.scalars(select(Recipe))] == ['other']

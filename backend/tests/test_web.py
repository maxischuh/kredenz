import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from app.core.config import Settings
from app.core.web import SECURITY_HEADERS, WebMiddleware
from app.main import create_app


@pytest.fixture
def client(tmp_path):
    (tmp_path/'secret.txt').write_text('outside')
    web = tmp_path/'web'
    (web/'assets').mkdir(parents=True)
    (web/'index.html').write_text('<!doctype html><title>Kredenz</title>')
    (web/'sw.js').write_text('// worker')
    (web/'assets/index-abc.js').write_text('export const text = 1;\n'*200)
    (web/'assets/font-abc.woff2').write_bytes(b'font'*1000)
    with TestClient(create_app(Settings(KREDENZ_WEB_DIR=web))) as client:
        yield client


@pytest.mark.parametrize('path', ['/', '/index.html', '/?user=alex', '/unknown/page', '/docs', '/openapi.json'])
def test_pages_open_the_interface_and_are_always_revalidated(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert '<title>Kredenz</title>' in response.text
    assert response.headers['content-type'].startswith('text/html')
    assert response.headers['cache-control'] == 'no-cache'


def test_an_unchanged_page_is_not_sent_again(client):
    etag = client.get('/').headers['etag']
    assert client.get('/', headers={'If-None-Match': etag}).status_code == 304


def test_assets_are_cached_and_compressed(client):
    response = client.get('/assets/index-abc.js')
    assert response.headers['cache-control'] == 'max-age=31536000'
    assert response.headers['content-encoding'] == 'gzip'
    assert response.headers['content-type'].startswith('text/javascript')
    font = client.get('/assets/font-abc.woff2')
    assert font.headers['content-type'] == 'font/woff2'
    assert 'content-encoding' not in font.headers


def test_a_missing_asset_is_never_answered_with_the_page(client):
    response = client.get('/assets/index-old.js')
    assert response.status_code == 404
    assert 'cache-control' not in response.headers


@pytest.mark.parametrize('path', ['/../secret.txt', '/%2e%2e/secret.txt', '/assets/%2e%2e/%2e%2e/secret.txt', '//etc/passwd'])
def test_files_outside_the_interface_stay_private(client, path):
    response = client.get(path)
    assert 'outside' not in response.text and 'root:' not in response.text


def test_the_api_keeps_its_own_answers(client):
    assert client.get('/api/v1/health/live').json() == {'status': 'ok'}
    for path in ('/api', '/api/unknown'):
        missing = client.get(path)
        assert missing.status_code == 404
        assert missing.json()['error']['code'] == 'HTTP_ERROR'
    assert client.post('/').status_code == 405


def test_answers_with_the_csrf_token_are_never_compressed(tmp_path):
    async def answer(request):
        return PlainTextResponse('x'*5000)
    client = TestClient(WebMiddleware(Starlette(routes=[Route('/api/{path:path}', answer)]), directory=tmp_path))
    for path in ('/api/v1/me', '/api/v1/sessions'):
        response = client.get(path)
        assert len(response.text) == 5000
        assert 'content-encoding' not in response.headers
    assert client.get('/api/v1/recipes').headers['content-encoding'] == 'gzip'


@pytest.mark.parametrize('path', ['/', '/assets/index-abc.js', '/assets/missing.js', '/api/v1/health/live', '/api/unknown'])
def test_every_answer_carries_the_security_headers(client, path):
    headers = client.get(path).headers
    assert {name: headers.get(name) for name in SECURITY_HEADERS} == SECURITY_HEADERS


def test_without_a_built_interface_only_the_api_is_served():
    with TestClient(create_app(Settings())) as client:
        assert client.get('/').status_code == 404
        assert client.get('/openapi.json').status_code == 200

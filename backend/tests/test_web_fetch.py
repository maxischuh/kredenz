from contextlib import contextmanager
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

import pytest

from app.modules.imports import web_fetch
from app.modules.imports.parser import ImportFailure
from app.modules.imports.web_fetch import fetch, is_public, web_address


@pytest.mark.parametrize('value,expected', [
    ('recipes.example/a b', 'https://recipes.example/a%20b'), (' HTTP://Recipes.Example ', 'http://recipes.example/'),
    ('https://köche.example/süß?q=ü&x=%20#top', 'https://xn--kche-5qa.example/s%C3%BC%C3%9F?q=%C3%BC&x=%20'),
    ('https://recipes.example:443/a', 'https://recipes.example/a'),
])
def test_addresses_become_requestable(value, expected):
    assert web_address(value) == expected


@pytest.mark.parametrize('value', ['', 'file:///etc/passwd', 'javascript:alert(1)', 'https://user:pw@recipes.example/', 'http://recipes.example:8080/',
                                   'https://', 'https://a b.example/', 'https://recipes.example/\r\nX: y', 'https://recipes.example:99999/'])
def test_unusable_addresses(value):
    with pytest.raises(ImportFailure) as error:
        web_address(value)
    assert error.value.code == 'INVALID_URL'


@pytest.mark.parametrize('address,public', [
    ('93.184.215.14', True), ('2606:2800:21f:cb07:6820:80da:af6b:8b2c', True), ('64:ff9b::5db8:d70e', True),
    ('127.0.0.1', False), ('10.0.0.1', False), ('172.17.0.1', False), ('192.168.1.1', False), ('169.254.169.254', False), ('100.64.0.1', False),
    ('0.0.0.0', False), ('224.0.0.1', False), ('::1', False), ('::', False), ('fe80::1', False), ('fd00::1', False), ('ff02::1', False),
    ('::ffff:192.168.1.1', False), ('64:ff9b::c0a8:101', False), ('2002:c0a8:101::1', False), ('::7f00:1', False),
])
def test_only_public_addresses(address, public):
    assert is_public(address) is public


def code(url, **options):
    with pytest.raises(ImportFailure) as error:
        fetch(url, **options)
    return error.value.code


@pytest.mark.parametrize('url', ['http://localhost/', 'http://127.0.0.1/', 'http://[::1]/', 'http://2130706433/', 'http://0x7f.1/'])
def test_local_targets_are_refused_before_connecting(url, monkeypatch):
    monkeypatch.setattr(web_fetch.socket, 'create_connection', lambda *a, **k: pytest.fail('connected'))
    assert code(url) == 'PRIVATE_ADDRESS'


def test_a_name_with_any_private_address_is_refused(monkeypatch):
    monkeypatch.setattr(web_fetch.socket, 'getaddrinfo', lambda *a, **k: [(0, 0, 0, '', ('93.184.215.14', 80)), (0, 0, 0, '', ('192.168.1.1', 80))])
    monkeypatch.setattr(web_fetch.socket, 'create_connection', lambda *a, **k: pytest.fail('connected'))
    assert code('http://recipes.example/') == 'PRIVATE_ADDRESS'


@contextmanager
def site(monkeypatch, answers):
    """Serve answers locally as if recipes.example were a public address."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, dict(self.headers)))
            status, headers, body = answers[self.path]
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def log_message(self, *values):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    real, connect = web_fetch.socket.getaddrinfo, web_fetch.socket.create_connection
    monkeypatch.setattr(web_fetch.socket, 'getaddrinfo', lambda host, *a, **k: [(0, 0, 0, '', ('93.184.215.14', 80))] if host == 'recipes.example' else real(host, *a, **k))
    monkeypatch.setattr(web_fetch.socket, 'create_connection', lambda address, **k: connect(('127.0.0.1', server.server_port) if address[0] == '93.184.215.14' else pytest.fail('connected'), **k))
    try:
        yield seen
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_pages_redirects_compression_and_failures(monkeypatch):
    answers = {
        '/old': (301, {'Location': '/new?a=1'}, b''), '/new?a=1': (200, {'Content-Type': 'text/html', 'Content-Encoding': 'gzip'}, gzip.compress(b'<html>ok')),
        '/loop': (302, {'Location': '/loop'}, b''), '/inside': (302, {'Location': 'http://192.168.1.1/admin'}, b''), '/file': (302, {'Location': 'file:///etc/passwd'}, b''),
        '/gone': (404, {}, b''), '/blocked': (403, {}, b''), '/broken': (500, {}, b''),
        '/large': (200, {}, b'x' * (web_fetch.PAGE_BYTES + 1)), '/bomb': (200, {'Content-Encoding': 'gzip'}, gzip.compress(b'x' * (web_fetch.PAGE_BYTES * 4))),
        '/damaged': (200, {'Content-Encoding': 'gzip'}, b'not gzip'),
    }
    with site(monkeypatch, answers) as seen:
        result = fetch('http://recipes.example/old')
        assert (result.url, result.content_type, result.body) == ('http://recipes.example/new?a=1', 'text/html', b'<html>ok')
        assert seen[0][1]['Host'] == 'recipes.example' and 'Cookie' not in seen[0][1] and 'Referer' not in seen[0][1]
        for path, expected in {'loop': 'PAGE_UNREACHABLE', 'inside': 'PRIVATE_ADDRESS', 'file': 'INVALID_URL', 'gone': 'PAGE_NOT_FOUND', 'blocked': 'PAGE_REFUSED',
                               'broken': 'PAGE_UNREACHABLE', 'large': 'IMPORT_LIMIT', 'bomb': 'IMPORT_LIMIT', 'damaged': 'PAGE_UNREACHABLE'}.items():
            assert code('http://recipes.example/' + path) == expected, path
        assert sum(path == '/loop' for path, _ in seen) == web_fetch.REDIRECTS + 1


def test_a_page_that_drips_is_cut_off(monkeypatch):
    monkeypatch.setattr(web_fetch, 'TOTAL_SECONDS', -1)
    with site(monkeypatch, {'/slow': (200, {}, b'x')}):
        assert code('http://recipes.example/slow') == 'PAGE_UNREACHABLE'

"""The update button: what is offered, who may start it, and what the updater asks Docker to do."""
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
from socketserver import ThreadingMixIn, UnixStreamServer
import subprocess
import tempfile
import threading
import time

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.main import create_app
from app.modules.updates.service import newest, order
from app.updater import SOCKET, Docker, Updater, handler, plain

ORDERED = ['0.1.0-beta.2', '0.1.0-beta.10', '0.1.0-rc.1', '0.1.0', '0.1.1', '0.2.0-beta.1', '0.2.0', '0.10.0', '1.0.0']
ORIGIN = {'origin': 'https://testserver'}


def serve(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def release(version, page='https://example.invalid/'):
    return {'tag_name': 'v' + version, 'html_url': page + version}


def test_versions_are_ordered_as_in_update_sh():
    assert sorted(reversed(ORDERED), key=order) == ORDERED
    script = (Path(__file__).parents[2] / 'update.sh').read_text()
    function = re.search(r'^newer\(\) \{.*?^\}', script, re.M | re.S)[0]
    pairs = [(a, b) for a in ORDERED for b in ORDERED]
    calls = '\n'.join(f"newer '{a}' '{b}'" for a, b in pairs)
    answers = subprocess.run(['sh', '-c', function + '\n' + calls], capture_output=True, text=True, check=True).stdout.split()
    assert answers == [max(pair, key=order) for pair in pairs]


def test_betas_are_offered_only_to_those_who_run_one():
    releases = [release('0.3.0-beta.1'), release('0.2.0'), release('0.1.0'), {'tag_name': 'ios-9.0.0'}, {}]
    assert newest('0.1.0', releases) == ('0.2.0', 'https://example.invalid/0.2.0')
    assert newest('0.2.0-beta.1', releases) == ('0.3.0-beta.1', 'https://example.invalid/0.3.0-beta.1')
    assert newest('0.3.0', releases) == ('0.3.0', None)
    assert newest('0.1.0', [release('0.2.0', 'javascript:')]) == ('0.2.0', None)


@pytest.fixture
def web():
    """Stands in for GitHub (GET /releases) and for the updater (/)."""
    class Answers(BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.asked.append((self.command, self.path))
            body = self.server.releases if self.path == '/releases' else self.server.updater
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        do_POST = do_GET

        def log_message(self, *arguments):
            pass

    server = serve(HTTPServer(('127.0.0.1', 0), Answers))
    server.asked, server.releases, server.updater = [], [release('99.0.0')], {'state': 'idle', 'output': ''}
    server.url = f'http://127.0.0.1:{server.server_port}/'
    yield server
    server.shutdown()
    server.server_close()


def client(**settings):
    app = create_app(Settings(KREDENZ_ALLOWED_ORIGINS=['https://testserver'], **settings))
    return TestClient(app, base_url='https://testserver')


def test_an_installation_without_the_updater_only_reports(web):
    api = client(KREDENZ_RELEASES=web.url + 'releases')
    before = api.get('/api/v1/admin/updates').json()
    assert (before['state'], before['output']) == (None, '') and web.asked == []
    # A beta may see the stable release; nothing is asked before a person wants to know.
    found = api.get('/api/v1/admin/updates/newest').json()
    assert found == {'version': before['version'], 'newest': '99.0.0', 'page': 'https://example.invalid/99.0.0'}
    refused = api.post('/api/v1/admin/updates', headers=ORIGIN)
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'UPDATER_MISSING'


def test_only_the_own_origin_starts_an_update(web):
    api = client(KREDENZ_UPDATER_URL=web.url)
    assert api.get('/api/v1/admin/updates').json()['state'] == 'idle'
    for headers in ({}, {'origin': 'https://elsewhere.invalid'}):
        assert api.post('/api/v1/admin/updates', headers=headers).json()['error']['code'] == 'INVALID_ORIGIN'
    assert [method for method, _ in web.asked] == ['GET']
    web.updater = {'state': 'running', 'output': 'Backing up'}
    started = api.post('/api/v1/admin/updates', headers=ORIGIN)
    assert started.status_code == 202 and started.json()['state'] == 'running' and started.json()['output'] == 'Backing up'
    assert web.asked[-1] == ('POST', '/')


def test_unreachable_services_are_reported(web):
    web.releases = {'message': 'rate limit'}
    api = client(KREDENZ_RELEASES=web.url + 'releases', KREDENZ_UPDATER_URL='http://127.0.0.1:1')
    failed = api.get('/api/v1/admin/updates/newest')
    assert failed.status_code == 502 and failed.json()['error']['code'] == 'UPDATE_CHECK_FAILED'
    assert api.get('/api/v1/admin/updates').json()['state'] is None
    assert api.post('/api/v1/admin/updates', headers=ORIGIN).status_code == 409


class FakeDocker:
    """Answers the few requests the updater makes, over a real socket."""
    def __init__(self, path):
        self.requests, self.containers, self.pull, self.has_tools = [], {}, [{'status': 'Pulled'}], True
        self.containers['self'] = {
            'Config': {'Image': 'example/kredenz:1.0.0', 'Labels': {
                'com.docker.compose.project': 'mise', 'com.docker.compose.project.working_dir': '/srv/kredenz'}},
            'Mounts': [{'Source': '/run/user/1000/docker.sock', 'Destination': SOCKET}]}
        fake = self

        class Answers(BaseHTTPRequestHandler):
            def answer(self):
                length = int(self.headers.get('Content-Length') or 0)
                status, body = fake.answer(self.command, self.path, json.loads(self.rfile.read(length)) if length else None)
                self.send_response(status)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = do_DELETE = answer

            def address_string(self):
                return 'socket'

            def log_message(self, *arguments):
                pass

        class Server(ThreadingMixIn, UnixStreamServer):
            daemon_threads = True

        self.server = serve(Server(path, Answers))

    def answer(self, method, path, body):
        self.requests.append((method, path, body))
        if path.startswith('/images/create'):
            return 200, b'\r\n'.join(json.dumps(step).encode() for step in self.pull)
        if path.startswith('/images/'):
            return (200, b'{}') if self.has_tools else (404, b'{"message":"no such image"}')
        if path.startswith('/containers/create'):
            self.containers['mise-update'] = {'Config': body, 'State': {'Status': 'created', 'ExitCode': 0}}
            return 201, b'{}'
        name = path.split('/')[2].split('?')[0]
        if name not in self.containers:
            return 404, b'{"message":"no such container"}'
        if method == 'DELETE':
            del self.containers[name]
        elif path.endswith('/start'):
            self.containers[name]['State']['Status'] = 'running'
        elif '/logs' in path:
            return 200, b''.join(bytes([1, 0, 0, 0]) + len(piece).to_bytes(4) + piece for piece in (b'Backing up\n', 'für später\n'.encode()))
        return 200, json.dumps(self.containers.get(name)).encode()

    def finish(self, code):
        self.containers['mise-update']['State'] = {'Status': 'exited', 'ExitCode': code}


@pytest.fixture
def docker():
    # Socket paths are limited to about 100 characters, so pytest's own folder is too deep.
    folder = tempfile.mkdtemp(prefix='kredenz-')
    fake = FakeDocker(folder + '/d.sock')
    fake.path = folder + '/d.sock'
    yield fake
    fake.server.shutdown()
    fake.server.server_close()
    shutil.rmtree(folder)


def settled(updater):
    for _ in range(200):
        if not updater.preparing:
            return updater.status()
        time.sleep(.01)
    raise AssertionError('The update never started.')


def test_an_update_runs_the_script_of_the_installation_once(docker, monkeypatch):
    monkeypatch.setenv('KREDENZ_RELEASES', 'https://example.invalid/releases')
    monkeypatch.setenv('KREDENZ_REPOSITORY', '')
    updater = Updater(Docker(docker.path), 'self')
    assert updater.status() == {'state': 'idle', 'output': ''}
    updater.start()
    assert settled(updater) == {'state': 'running', 'output': 'Backing up\nfür später'}
    updater.start()
    created = [body for method, path, body in docker.requests if path.startswith('/containers/create')]
    assert len(created) == 1
    body = created[0]
    assert body['Entrypoint'][-1].endswith('exec sh ./update.sh') and body['Env'] == ['KREDENZ_RELEASES=https://example.invalid/releases']
    assert body['WorkingDir'] == '/srv/kredenz'
    assert [(mount['Source'], mount['Target']) for mount in body['HostConfig']['Mounts']] == [
        ('/run/user/1000/docker.sock', SOCKET), ('/srv/kredenz', '/srv/kredenz')]


def test_a_failure_stays_visible_until_another_version_runs(docker):
    updater = Updater(Docker(docker.path), 'self')
    updater.start()
    settled(updater)
    docker.finish(1)
    assert updater.status() == {'state': 'failed', 'output': 'Backing up\nfür später'}
    docker.containers['self']['Config']['Image'] = 'example/kredenz:1.0.1'
    assert Updater(Docker(docker.path), 'self').status()['state'] == 'idle'
    # Trying again replaces the finished container.
    updater.start()
    assert settled(updater)['state'] == 'running'
    docker.finish(0)
    assert updater.status() == {'state': 'idle', 'output': ''}


def test_a_failed_download_is_reported_unless_the_tools_are_there(docker):
    docker.pull = [{'status': 'Pulling'}, {'error': 'no route to host'}]
    updater = Updater(Docker(docker.path), 'self')
    updater.start()
    assert settled(updater)['state'] == 'running'
    docker.finish(0)
    docker.has_tools = False
    updater.start()
    assert settled(updater) == {'state': 'failed', 'output': 'Could not download docker:28-cli: no route to host'}


def test_requests_carry_no_parameters(docker):
    updater = Updater(Docker(docker.path), 'self')
    server = serve(ThreadingHTTPServer(('127.0.0.1', 0), handler(updater)))
    try:
        api = client(KREDENZ_UPDATER_URL=f'http://127.0.0.1:{server.server_port}/?version=0.0.1')
        assert api.get('/api/v1/admin/updates').json()['state'] == 'idle'
        assert api.post('/api/v1/admin/updates', headers=ORIGIN).json()['state'] == 'running'
        settled(updater)
        assert '0.0.1' not in json.dumps(docker.requests)
        docker.server.shutdown()
        docker.server.server_close()
        Path(docker.path).unlink()
        assert api.get('/api/v1/admin/updates').json()['state'] == 'failed'
    finally:
        server.shutdown()
        server.server_close()


def test_incomplete_docker_output_does_not_fail():
    assert plain(b'') == '' and plain(b'\x01\0\0\0\0\0\0\x09abc') == 'abc'

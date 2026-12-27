"""Installs the newest release when Kredenz asks for it. Runs in its own optional container.

Access to Docker is access to the whole server, and Kredenz has no passwords. So only this container gets
the Docker socket. It publishes no port, only `web` reaches it, and it understands one request without any
parameters: run the installation's own update.sh.

The script runs in another container beside this one, because an update replaces both `web` and this one.
That container stays after it has finished, so its result survives the replacement.
"""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import signal
import socket
import sys
import threading
from urllib.parse import quote, urlencode

PORT = 8001
SOCKET = '/var/run/docker.sock'
# Has the Docker command line and Compose. Version 28 speaks to old and new Docker servers alike.
TOOLS, TOOLS_TAG = 'docker', '28-cli'
LINES = 20
FROM = 'kredenz.update-from'
# Files the update creates belong to the owner of the installation, not to root.
SCRIPT = 'SUDO_USER=$(stat -c %u:%g .) && export SUDO_USER && exec sh ./update.sh'


class DockerError(Exception):
    pass


class Docker:
    def __init__(self, path=SOCKET):
        self.path = path

    def request(self, method, path, body=None, *, timeout=30, accept=()):
        connection = HTTPConnection('docker', timeout=timeout)
        connection.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        connection.sock.settimeout(timeout)
        try:
            connection.sock.connect(self.path)
            connection.request(method, path, None if body is None else json.dumps(body), {'Content-Type': 'application/json'})
            response = connection.getresponse()
            content = response.read()
        except OSError as error:
            raise DockerError(f'Docker does not answer: {error}') from None
        finally:
            connection.close()
        if response.status >= 400 and response.status not in accept:
            try:
                reason = json.loads(content)['message']
            except (ValueError, KeyError, TypeError):
                reason = response.status
            raise DockerError(f'Docker refused: {reason}')
        return response.status, content

    def inspect(self, container):
        status, content = self.request('GET', f'/containers/{quote(container)}/json', accept=(404,))
        return None if status == 404 else json.loads(content)


def plain(stream: bytes) -> str:
    """Docker puts eight bytes with the length before every piece of output."""
    output = bytearray()
    while len(stream) >= 8:
        size = int.from_bytes(stream[4:8])
        output += stream[8:8 + size]
        stream = stream[8 + size:]
    return output.decode(errors='replace')


class Updater:
    def __init__(self, docker, container):
        self.docker = docker
        own = docker.inspect(container)
        if own is None:
            raise DockerError('This container was not found.')
        labels = own['Config']['Labels']
        self.image = own['Config']['Image']
        self.folder = labels['com.docker.compose.project.working_dir']
        self.name = labels['com.docker.compose.project'] + '-update'
        self.socket = next(mount['Source'] for mount in own['Mounts'] if mount['Destination'] == SOCKET)
        self.lock = threading.Lock()
        self.preparing = False
        self.problem = None

    def status(self):
        if self.preparing:
            return {'state': 'running', 'output': ''}
        if self.problem:
            return {'state': 'failed', 'output': self.problem}
        run = self.docker.inspect(self.name)
        if run is None:
            return {'state': 'idle', 'output': ''}
        # A failure counts only until another version is installed.
        if run['State']['Status'] in ('created', 'running'):
            state = 'running'
        elif run['State']['ExitCode'] and run['Config']['Labels'].get(FROM) == self.image:
            state = 'failed'
        else:
            return {'state': 'idle', 'output': ''}
        _, output = self.docker.request('GET', f'/containers/{quote(self.name)}/logs?stdout=1&stderr=1&tail={LINES}')
        return {'state': state, 'output': plain(output).strip()}

    def start(self):
        """Begin an update, unless one is running."""
        with self.lock:
            if self.status()['state'] == 'running':
                return
            self.preparing, self.problem = True, None
        threading.Thread(target=self._begin, daemon=True).start()

    def _begin(self):
        try:
            self._run()
        except Exception as error:
            self.problem = str(error) if isinstance(error, DockerError) else f'The update could not start: {error!r}'
            print(self.problem, file=sys.stderr, flush=True)
        finally:
            self.preparing = False

    def _run(self):
        name = quote(self.name)
        self._fetch_tools()
        self.docker.request('DELETE', f'/containers/{name}?force=1', accept=(404,))
        passed = [f'{key}={os.environ[key]}' for key in ('KREDENZ_REPOSITORY', 'KREDENZ_RELEASES') if os.environ.get(key)]
        self.docker.request('POST', f'/containers/create?name={name}', {
            'Image': f'{TOOLS}:{TOOLS_TAG}', 'Entrypoint': ['sh', '-c', SCRIPT], 'Cmd': [], 'Env': passed,
            # Compose needs the same path as on the server, because it notes it on every container.
            'WorkingDir': self.folder, 'Labels': {FROM: self.image},
            'HostConfig': {'Mounts': [{'Type': 'bind', 'Source': source, 'Target': target}
                                      for source, target in ((self.socket, SOCKET), (self.folder, self.folder))],
                           'SecurityOpt': ['label=disable']}})
        self.docker.request('POST', f'/containers/{name}/start')

    def _fetch_tools(self):
        problem = None
        try:
            _, progress = self.docker.request('POST', '/images/create?' + urlencode({'fromImage': TOOLS, 'tag': TOOLS_TAG}), timeout=900)
            # Docker reports a failed download inside a successful answer.
            problem = next((step['error'] for step in map(json.loads, progress.splitlines()) if 'error' in step), None)
        except DockerError as error:
            problem = str(error)
        if problem and self.docker.request('GET', f'/images/{TOOLS}:{TOOLS_TAG}/json', accept=(404,))[0] == 404:
            raise DockerError(f'Could not download {TOOLS}:{TOOLS_TAG}: {problem}')


def handler(updater):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.answer(lambda: None)

        def do_POST(self):
            self.answer(updater.start)

        def answer(self, act):
            try:
                act()
                body = updater.status()
            except DockerError as error:
                body = {'state': 'failed', 'output': str(error)}
            content = json.dumps(body).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *arguments):
            """Kredenz asks every few seconds during an update; that is not worth a log."""

    return Handler


def main():
    # As the first process of a container it would otherwise ignore the request to stop.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    updater = Updater(Docker(), socket.gethostname())
    ThreadingHTTPServer(('', PORT), handler(updater)).serve_forever()


if __name__ == '__main__':
    main()

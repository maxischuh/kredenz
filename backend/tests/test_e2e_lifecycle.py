"""The real browser harness must stop its disposable database on SIGTERM."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

import pytest


def test_browser_server_sigterm_stops_postgres_and_removes_only_its_temporary_directory(tmp_path):
    binaries = os.environ.get('KREDENZ_TEST_POSTGRES_BIN')
    if not binaries:
        pytest.skip('Set KREDENZ_TEST_POSTGRES_BIN to PostgreSQL 16 binaries')
    metadata = tmp_path/'lifecycle.json'
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1', 0))
        port = reservation.getsockname()[1]
    environment = {**os.environ, 'KREDENZ_E2E_LIFECYCLE_FILE': str(metadata), 'KREDENZ_E2E_API_PORT': str(port)}
    with (tmp_path/'browser-server.log').open('wb') as log:
        process = subprocess.Popen([sys.executable, str(Path(__file__).with_name('serve_e2e.py'))], env=environment, stdout=log, stderr=subprocess.STDOUT)
        data = None
        try:
            deadline = time.monotonic()+40
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    with urlopen(f'http://127.0.0.1:{port}/api/v1/health/ready', timeout=.25) as response:
                        if response.status == 200:
                            break
                except (URLError, TimeoutError):
                    time.sleep(.05)
            else:
                pytest.fail('The disposable browser server did not become ready.')
            data = json.loads(metadata.read_text())
            assert Path(data['directory']).name.startswith('kredenz-e2e-')
            process.terminate()
            assert process.wait(timeout=15) == 0
            assert not Path(data['directory']).exists()
            deadline = time.monotonic()+5
            while time.monotonic() < deadline:
                try:
                    os.kill(data['postgres_pid'], 0)
                except ProcessLookupError:
                    break
                time.sleep(.05)
            else:
                pytest.fail('The browser server left a disposable PostgreSQL process running.')
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            # Keep a failing regression self-cleaning too; never inspect or stop
            # another database. This path came only from this spawned test server.
            if data and (Path(data['directory'])/'db/postmaster.pid').exists():
                subprocess.run([str(Path(binaries)/'pg_ctl'), '-D', str(Path(data['directory'])/'db'), '-w', 'stop', '-m', 'fast'], check=True, capture_output=True)

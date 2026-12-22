"""Every household-scoped route rejects anonymous callers and non-members before touching data."""
import re
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from test_accounts import client
from test_imports import imports_api  # noqa: F401

METHODS = ('get', 'post', 'put', 'patch', 'delete')


def household_operations(app):
    schema = app.openapi()
    return [(method.upper(), path) for path, item in sorted(schema['paths'].items()) if path.startswith('/api/v1/households/{household_id}')
            for method in METHODS if method in item]


def concrete(path, household_id):
    return re.sub(r'\{(\w+)\}', lambda match: str(household_id) if match.group(1) == 'household_id' else str(uuid4()), path)


def test_every_household_operation_rejects_anonymous_and_foreign_callers(imports_api):
    _, _, ids, app, a = imports_api
    operations = household_operations(app)
    assert len(operations) >= 90  # the audit must actually cover the API surface
    outsider, anonymous = client(app, 'c'), TestClient(app, base_url='https://testserver')
    own = f'{ids["x"]}'
    anonymous_status, foreign_status = {}, {}
    for method, path in operations:
        url = concrete(path, own)
        anonymous_status[(method, path)] = anonymous.request(method, url, headers={'origin': outsider.headers['origin']}, json={} if method != 'GET' else None).status_code
        foreign_status[(method, path)] = outsider.request(method, url, json={} if method != 'GET' else None).status_code
    assert {key: code for key, code in anonymous_status.items() if code != 401} == {}
    assert {key: code for key, code in foreign_status.items() if code != 404} == {}


def test_household_websocket_requires_an_active_membership(imports_api):
    _, _, ids, app, a = imports_api
    outsider = client(app, 'c')
    url = f'/api/v1/households/{ids["x"]}/shopping/notifications'
    for caller in (TestClient(app, base_url='https://testserver'), outsider):
        with pytest.raises(WebSocketDisconnect):
            with caller.websocket_connect(url, headers={'origin': outsider.headers['origin']}) as socket:
                socket.receive_text()

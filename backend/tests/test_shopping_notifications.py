"""Synthetic session/membership revocation on the notification channel."""
import pytest
from starlette.websockets import WebSocketDisconnect

from test_accounts import client
from test_imports import imports_api
from test_shopping_sync import manual, check


def test_notification_is_private_revision_only_and_changes_after_committed_write(imports_api):
    _, _, ids, app, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    item = manual(a, root)
    with a.websocket_connect('wss://testserver'+root+'/shopping/notifications') as socket:
        initial = socket.receive_json()
        assert set(initial) == {'type', 'revision'} and initial['type'] == 'shopping.changed'
        changed, _ = check(a, root, item)
        assert changed.status_code == 200
        assert socket.receive_json()['revision'] == initial['revision']+1


def test_membership_revocation_closes_existing_socket_and_rejects_reconnect(imports_api):
    _, _, ids, app, a = imports_api
    b, c = client(app, 'b'), client(app, 'c')
    root = f'/api/v1/households/{ids["x"]}'
    path = root+'/shopping/notifications'
    with pytest.raises(WebSocketDisconnect) as foreign:
        with c.websocket_connect('wss://testserver'+path):
            pass
    assert foreign.value.code == 4404
    with b.websocket_connect('wss://testserver'+path) as socket:
        socket.receive_json()
        assert a.delete(root.replace('/households/', '/admin/households/')+'/members/'+str(ids['bx'])).status_code == 204
        with pytest.raises(WebSocketDisconnect) as removed:
            socket.receive_json()
        assert removed.value.code == 4404
    with pytest.raises(WebSocketDisconnect) as reconnect:
        with b.websocket_connect('wss://testserver'+path):
            pass
    assert reconnect.value.code == 4404


def test_socket_rejects_cross_origin_and_closes_after_logout(imports_api):
    _, _, ids, _, a = imports_api
    path = f'/api/v1/households/{ids["x"]}/shopping/notifications'
    with pytest.raises(WebSocketDisconnect) as origin:
        with a.websocket_connect('wss://testserver'+path, headers={'origin': 'https://other.invalid'}):
            pass
    assert origin.value.code == 4403
    with a.websocket_connect('wss://testserver'+path) as socket:
        socket.receive_json()
        assert a.delete('/api/v1/sessions/current').status_code == 204
        with pytest.raises(WebSocketDisconnect) as revoked:
            socket.receive_json()
        assert revoked.value.code == 4401
    with pytest.raises(WebSocketDisconnect) as anonymous:
        with a.websocket_connect('wss://testserver'+path):
            pass
    assert anonymous.value.code == 4401


def test_disabled_account_closes_socket_without_a_new_notification(imports_api):
    from sqlalchemy.orm import Session
    from app.modules.accounts.models import User
    from test_accounts import NOW
    _, engine, ids, _, a = imports_api
    path = f'/api/v1/households/{ids["x"]}/shopping/notifications'
    with a.websocket_connect('wss://testserver'+path) as socket:
        socket.receive_json()
        with Session(engine) as db, db.begin():
            db.get(User, ids['a']).disabled_at = NOW
        with pytest.raises(WebSocketDisconnect) as disabled:
            socket.receive_json()
        assert disabled.value.code == 4401

"""Private revision notifications; PostgreSQL remains the source of truth.

Polling one indexed list row works across API processes without an in-memory
broadcast registry. Every poll rechecks session and current membership. Events
contain no shopping contents or votes; clients fetch the authorized HTTP list.
"""
import asyncio
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.auth import COOKIE_NAME, token_digest
from app.modules.accounts.models import LoginSession, Membership, User
from .models import ShoppingList

router = APIRouter()


def current_revision(app, cookie, household_id):
    with Session(app.state.database_engine) as db:
        session = db.scalar(select(LoginSession).join(User).where(
            LoginSession.token_digest == token_digest(cookie), LoginSession.revoked_at.is_(None),
            LoginSession.expires_at > app.state.clock(), User.disabled_at.is_(None))) if cookie else None
        if session is None:
            return 4401, None
        membership = db.scalar(select(Membership.id).where(Membership.household_id == household_id,
                              Membership.user_id == session.user_id, Membership.left_at.is_(None)))
        if membership is None:
            return 4404, None
        revision = db.scalar(select(ShoppingList.revision).where(ShoppingList.household_id == household_id))
        return None, revision or 0


@router.websocket('/api/v1/households/{household_id}/shopping/notifications')
async def notifications(socket: WebSocket, household_id: UUID):
    if socket.headers.get('origin') not in socket.app.state.settings.allowed_origins:
        await socket.close(code=4403)
        return
    cookie = socket.cookies.get(COOKIE_NAME, '')
    previous, heartbeat = None, 0
    accepted = False
    try:
        while True:
            code, revision = await run_in_threadpool(current_revision, socket.app, cookie, household_id)
            if code:
                await socket.close(code=code)
                return
            if not accepted:
                await socket.accept()
                accepted = True
            if revision != previous or heartbeat >= 20:
                await asyncio.wait_for(socket.send_json({'type': 'shopping.changed', 'revision': revision}), timeout=3)
                previous, heartbeat = revision, 0
            try:
                message = await asyncio.wait_for(socket.receive(), timeout=1)
                if message['type'] == 'websocket.disconnect':
                    return
                # This channel only sends notifications. Mutations use HTTP with
                # Origin, CSRF, revision and persisted idempotency protection.
                await socket.close(code=1008)
                return
            except asyncio.TimeoutError:
                heartbeat += 1
    except (WebSocketDisconnect, asyncio.TimeoutError):
        return
    except SQLAlchemyError:
        await socket.close(code=1013)

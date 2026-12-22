from dataclasses import dataclass
import hashlib
import secrets
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import fail
from app.modules.accounts.models import Household, LoginSession, Membership, User

COOKIE_NAME = 'kredenz_session'
# Sessions only remember which user a browser chose. There are no credentials: anyone who can
# reach the app can open any user, so the network (LAN or VPN) is the access boundary.


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def require_origin(request: Request) -> None:
    if request.headers.get('origin') not in request.app.state.settings.allowed_origins:
        fail(403, 'INVALID_ORIGIN', 'This origin is not allowed.')


def require_session(request: Request, db: Session = Depends(get_db, scope='function')) -> LoginSession:
    token = request.cookies.get(COOKIE_NAME, '')
    session = db.scalar(select(LoginSession).join(User).where(
        LoginSession.token_digest == token_digest(token),
        LoginSession.revoked_at.is_(None),
        LoginSession.expires_at > request.app.state.clock(),
        User.disabled_at.is_(None),
    )) if token else None
    if session is None:
        fail(401, 'AUTH_REQUIRED', 'Choose a user first.')
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        require_origin(request)
        supplied = request.headers.get('x-csrf-token', '')
        if not secrets.compare_digest(supplied.encode(), session.csrf_token.encode()):
            fail(403, 'INVALID_CSRF', 'Reload the page and try again.')
    return session


@dataclass
class MembershipContext:
    membership: Membership
    household: Household


def require_membership(
    household_id: UUID, request: Request,
    session: LoginSession = Depends(require_session), db: Session = Depends(get_db, scope='function'),
) -> MembershipContext:
    query = select(Household).where(Household.id == household_id)
    # Serialize writes per household.
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        query = query.with_for_update()
    household = db.scalar(query)
    membership = db.scalar(select(Membership).where(
        Membership.household_id == household_id, Membership.user_id == session.user_id,
        Membership.left_at.is_(None),
    ))
    if household is None or membership is None:
        fail(404, 'NOT_FOUND', 'The household was not found.')
    return MembershipContext(membership, household)

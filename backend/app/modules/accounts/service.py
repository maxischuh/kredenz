from datetime import timedelta
import secrets
import unicodedata
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import token_digest
from app.core.errors import fail
from app.modules.accounts.models import Household, Installation, LoginSession, Membership, User, UserAvatar


def normalize_login(value: str) -> str:
    normalized = unicodedata.normalize('NFKC', value).strip().casefold()
    if not normalized or len(normalized) > 200:
        fail(422, 'INVALID_LOGIN', 'Enter a valid username.', 'login')
    return normalized


def find_user(db: Session, login: str) -> User:
    user = db.scalar(select(User).where(User.login_normalized == normalize_login(login), User.disabled_at.is_(None)))
    if user is None:
        fail(404, 'USER_NOT_FOUND', 'This user was not found.')
    return user


def create_user(db: Session, login: str, now) -> User:
    normalized = normalize_login(login)
    if db.scalar(select(User.id).where(User.login_normalized == normalized)):
        fail(409, 'LOGIN_EXISTS', 'This username already exists.', 'login')
    user = User(login_normalized=normalized, ui_language=db.get_one(Installation, 1).default_language, updated_at=now)
    db.add(user)
    db.flush()
    return user


def find_avatar(db: Session, user_id: UUID) -> UserAvatar | None:
    return db.scalar(select(UserAvatar).where(UserAvatar.user_id == user_id))


# Neighbors in this order are easy to tell apart, so small households get the clearest colors.
COLORS = ('orange', 'blue', 'green', 'purple', 'red', 'teal', 'pink', 'gray')


def taken_colors(db: Session, user_id: UUID) -> set[str]:
    """Colors of everyone sharing a household with this user, or nothing once all colors are in use."""
    own = select(Membership.household_id).where(Membership.user_id == user_id, Membership.left_at.is_(None))
    housemates = select(Membership.user_id).where(Membership.household_id.in_(own), Membership.left_at.is_(None), Membership.user_id != user_id)
    taken = {color or 'orange' for color in db.scalars(select(UserAvatar.color).select_from(User).outerjoin(UserAvatar, UserAvatar.user_id == User.id).where(User.id.in_(housemates)))}
    return taken if len(taken) < len(COLORS) else set()


def lock_colors(db: Session) -> None:
    # A user can share several households, so one row serializes all color changes of the installation.
    db.scalar(select(Installation.id).where(Installation.id == 1).with_for_update())


def choose_color(db: Session, user_id: UUID, color: str, now) -> UserAvatar:
    lock_colors(db)
    if color in taken_colors(db, user_id):
        fail(409, 'AVATAR_COLOR_TAKEN', 'Somebody in the household already uses this color.')
    return change_avatar(db, user_id, now, color=color)


def change_avatar(db: Session, user_id: UUID, now, **changes) -> UserAvatar:
    # The user lock also serializes the first change, when there is no avatar row yet.
    db.scalar(select(User.id).where(User.id == user_id).with_for_update())
    avatar = find_avatar(db, user_id)
    if avatar is None:
        avatar = UserAvatar(user_id=user_id, updated_at=now, **changes)
        db.add(avatar)
    else:
        for field, value in changes.items():
            setattr(avatar, field, value)
        avatar.revision += 1
        avatar.updated_at = now
    db.flush()
    return avatar


def create_household(db: Session, name: str, member_login: str | None, timezone: str, now) -> Household:
    if not name.strip() or len(name.strip()) > 200:
        fail(422, 'INVALID_NAME', 'Enter a household name.', 'name')
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        fail(422, 'INVALID_TIMEZONE', 'Enter a valid IANA time zone.', 'timezone')
    household = Household(name=name.strip(), timezone=timezone, updated_at=now)
    db.add(household)
    db.flush()
    if member_login is not None:
        add_member(db, household.id, member_login, now)
    return household


def open_session(db: Session, login: str, now, hours: int) -> tuple[LoginSession, str]:
    user = find_user(db, login)
    token = secrets.token_urlsafe(32)
    session = LoginSession(user_id=user.id, token_digest=token_digest(token),
                           csrf_token=secrets.token_urlsafe(32),
                           expires_at=now + timedelta(hours=hours), updated_at=now)
    db.add(session)
    db.flush()
    return session, token


def lock_household(db: Session, household_id: UUID) -> Household:
    household = db.scalar(select(Household).where(Household.id == household_id).with_for_update())
    if household is None:
        fail(404, 'NOT_FOUND', 'The household was not found.')
    return household


def add_member(db: Session, household_id: UUID, login_name: str, now) -> Membership:
    user = find_user(db, login_name)
    # Ending the demo deletes its users, so they never join a real household, nor real users the demo.
    if (user.demo is not None) != bool(db.scalar(select(Household.demo).where(Household.id == household_id))):
        fail(409, 'DEMO_ONLY', 'Demo users and real households stay apart.')
    if db.scalar(select(Membership.id).where(Membership.household_id == household_id,
                                            Membership.user_id == user.id, Membership.left_at.is_(None))):
        fail(409, 'ALREADY_MEMBER', 'This user is already a member.')
    member = Membership(household_id=household_id, user_id=user.id, joined_at=now, updated_at=now)
    db.add(member)
    db.flush()
    # Colors tell housemates apart, for example on the shopping list.
    lock_colors(db)
    avatar, taken = find_avatar(db, user.id), taken_colors(db, user.id)
    if (avatar.color if avatar else 'orange') in taken:
        change_avatar(db, user.id, now, color=next(color for color in COLORS if color not in taken))
    return member


def remove_member(db: Session, household_id: UUID, membership_id: UUID, now) -> None:
    member = db.scalar(select(Membership).where(Membership.household_id == household_id,
                                                Membership.id == membership_id, Membership.left_at.is_(None)))
    if member is None:
        fail(404, 'NOT_FOUND', 'This member was not found.')
    member.left_at = now
    member.updated_at = now
    member.revision += 1

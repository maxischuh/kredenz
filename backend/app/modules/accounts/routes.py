from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.auth import COOKIE_NAME, MembershipContext, require_membership, require_origin, require_session, token_digest
from app.core.database import get_db
from app.core.errors import ErrorResponse, fail
from app.modules.accounts import service
from app.modules.accounts.models import Household, Installation, LoginSession, Membership, User, UserAvatar
from app.modules.accounts.pictures import avatar_picture
from app.modules.accounts.schemas import (AdminHousehold, AvatarInput, AvatarResult, HouseholdInput, HouseholdResult, InstallationSettings, LanguageInput, LanguageResult, LoginInput,
                                          MemberCreated, MemberResult, MeResult, SessionResult, UserInput, UserResult)

router = APIRouter(prefix='/api/v1', responses={status: {'model': ErrorResponse} for status in (401,403,404,409,422,503)})


@router.get('/users', response_model=list[UserResult])
def users(db: Session = Depends(get_db, scope='function')):
    # The demo partner votes by itself and is nobody to choose.
    rows = db.scalars(select(User).where(User.disabled_at.is_(None), User.demo.is_distinct_from('partner')).order_by(User.login_normalized))
    return [UserResult(user_id=user.id, login=user.login_normalized, demo=user.demo is not None) for user in rows]


@router.get('/settings', response_model=InstallationSettings)
def installation_settings(db: Session = Depends(get_db, scope='function')):
    return InstallationSettings(default_language=db.get_one(Installation, 1).default_language)


@router.post('/sessions', response_model=SessionResult, dependencies=[Depends(require_origin)])
def choose_user(body: LoginInput, request: Request, response: Response, db: Session = Depends(get_db, scope='function')):
    settings = request.app.state.settings
    session, token = service.open_session(db, body.login, request.app.state.clock(), settings.session_hours)
    previous = request.cookies.get(COOKIE_NAME)
    if previous:
        old = db.scalar(select(LoginSession).where(LoginSession.token_digest == token_digest(previous)))
        if old is not None and old.revoked_at is None:
            old.revoked_at = request.app.state.clock()
            old.updated_at = old.revoked_at
            old.revision += 1
    response.set_cookie(COOKIE_NAME, token, httponly=True, secure=settings.cookie_secure,
                        samesite='lax', max_age=settings.session_hours * 3600, path='/')
    return SessionResult(user_id=session.user_id, csrf_token=session.csrf_token)


@router.delete('/sessions/current', status_code=204)
def logout(request: Request, response: Response, session: LoginSession = Depends(require_session)):
    session.revoked_at = request.app.state.clock()
    session.updated_at = session.revoked_at
    session.revision += 1
    response.delete_cookie(COOKIE_NAME, path='/', secure=request.app.state.settings.cookie_secure,
                           httponly=True, samesite='lax')


def avatar_result(avatar: UserAvatar | None) -> AvatarResult:
    return AvatarResult(color=avatar.color, picture_id=avatar.picture_id) if avatar else AvatarResult(color='orange', picture_id=None)


def active_members(db: Session, household_id: UUID) -> list[MemberResult]:
    rows = db.execute(select(Membership, User.login_normalized, UserAvatar.color, UserAvatar.picture_id).select_from(Membership).join(User).outerjoin(UserAvatar, UserAvatar.user_id == User.id).where(
        Membership.household_id == household_id, Membership.left_at.is_(None),
    ).order_by(User.login_normalized, Membership.id)).all()
    return [MemberResult(membership_id=member.id, user_id=member.user_id, login=login, avatar=AvatarResult(color=color or 'orange', picture_id=picture_id))
            for member, login, color, picture_id in rows]


@router.get('/me', response_model=MeResult)
def me(session: LoginSession = Depends(require_session), db: Session = Depends(get_db, scope='function')):
    user = db.get(User, session.user_id)
    households = db.scalars(select(Household).join(Membership).where(
        Membership.user_id == session.user_id, Membership.left_at.is_(None),
    ).order_by(Household.name, Household.id))
    return MeResult(user_id=user.id, login=user.login_normalized, csrf_token=session.csrf_token, ui_language=user.ui_language,
                    avatar=avatar_result(service.find_avatar(db, user.id)), taken_colors=sorted(service.taken_colors(db, user.id)), households=[
        HouseholdResult(id=household.id, name=household.name, timezone=household.timezone, demo=household.demo) for household in households
    ])


@router.get('/households/{household_id}/members', response_model=list[MemberResult])
def members(context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return active_members(db, context.household.id)


@router.get('/households/{household_id}/members/{membership_id}/picture', response_class=Response, responses={200: {'content': {'image/jpeg': {'schema': {'type': 'string', 'format': 'binary'}}}}})
def get_member_picture(membership_id: UUID, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    picture = db.scalar(select(UserAvatar.picture).join(Membership, Membership.user_id == UserAvatar.user_id).where(
        Membership.id == membership_id, Membership.household_id == context.household.id, Membership.left_at.is_(None)))
    if picture is None:
        fail(404, 'NOT_FOUND', 'There is no picture.')
    return Response(picture, media_type='image/jpeg')


@router.patch('/me', response_model=LanguageResult)
def set_language(body: LanguageInput, request: Request, session: LoginSession = Depends(require_session),
                 db: Session = Depends(get_db, scope='function')):
    user = db.scalar(select(User).where(User.id == session.user_id).with_for_update())
    if user.ui_language != body.ui_language:
        user.ui_language = body.ui_language
        user.revision += 1
        user.updated_at = request.app.state.clock()
    return LanguageResult(ui_language=user.ui_language)


@router.put('/me/avatar', response_model=AvatarResult)
def set_avatar_color(body: AvatarInput, request: Request, session: LoginSession = Depends(require_session),
                     db: Session = Depends(get_db, scope='function')):
    return avatar_result(service.choose_color(db, session.user_id, body.color, request.app.state.clock()))


@router.get('/me/avatar/picture', response_class=Response, responses={200: {'content': {'image/jpeg': {'schema': {'type': 'string', 'format': 'binary'}}}}})
def get_avatar_picture(session: LoginSession = Depends(require_session), db: Session = Depends(get_db, scope='function')):
    picture = db.scalar(select(UserAvatar.picture).where(UserAvatar.user_id == session.user_id))
    if picture is None:
        fail(404, 'NOT_FOUND', 'There is no picture.')
    return Response(picture, media_type='image/jpeg')


# The body is the image itself; the ordinary request limit applies because the client scales photos down first.
@router.put('/me/avatar/picture', response_model=AvatarResult, responses={413: {'model': ErrorResponse}}, openapi_extra={
    'requestBody': {'required': True, 'content': {'image/*': {'schema': {'type': 'string', 'format': 'binary'}}}}})
async def set_avatar_picture(request: Request, session: LoginSession = Depends(require_session),
                             db: Session = Depends(get_db, scope='function')):
    user_id = session.user_id
    data = await request.body()

    def save():
        picture = avatar_picture(data, request.app.state.settings.max_image_pixels)
        return service.change_avatar(db, user_id, request.app.state.clock(), picture_id=uuid4(), picture=picture)
    return avatar_result(await run_in_threadpool(save))


@router.delete('/me/avatar/picture', response_model=AvatarResult)
def remove_avatar_picture(request: Request, session: LoginSession = Depends(require_session),
                          db: Session = Depends(get_db, scope='function')):
    return avatar_result(service.change_avatar(db, session.user_id, request.app.state.clock(), picture_id=None, picture=None))


# Administration deliberately needs no user: it is where the first one is created.
# The exact Origin check still stops other websites from writing through a visitor's browser.
@router.get('/admin/households', response_model=list[AdminHousehold])
def admin_households(db: Session = Depends(get_db, scope='function')):
    return [AdminHousehold(id=household.id, name=household.name, timezone=household.timezone, members=active_members(db, household.id))
            for household in db.scalars(select(Household).where(Household.demo.is_(False)).order_by(Household.name, Household.id)).all()]


@router.post('/admin/households', response_model=HouseholdResult, status_code=201, dependencies=[Depends(require_origin)])
def admin_create_household(body: HouseholdInput, request: Request, db: Session = Depends(get_db, scope='function')):
    household = service.create_household(db, body.name, None, body.timezone, request.app.state.clock())
    return HouseholdResult(id=household.id, name=household.name, timezone=household.timezone)


@router.put('/admin/settings', response_model=InstallationSettings, dependencies=[Depends(require_origin)])
def admin_change_settings(body: InstallationSettings, request: Request, db: Session = Depends(get_db, scope='function')):
    installation = db.get_one(Installation, 1)
    installation.default_language = body.default_language
    installation.updated_at = request.app.state.clock()
    return body


@router.post('/admin/users', response_model=UserResult, status_code=201, dependencies=[Depends(require_origin)])
def admin_create_user(body: UserInput, request: Request, db: Session = Depends(get_db, scope='function')):
    now = request.app.state.clock()
    user = service.create_user(db, body.login, now)
    if body.household_id is not None:
        household = service.lock_household(db, body.household_id)
        service.add_member(db, household.id, user.login_normalized, now)
    return UserResult(user_id=user.id, login=user.login_normalized)


@router.post('/admin/households/{household_id}/members', response_model=MemberCreated, status_code=201, dependencies=[Depends(require_origin)])
def admin_add_member(household_id: UUID, body: LoginInput, request: Request, db: Session = Depends(get_db, scope='function')):
    household = service.lock_household(db, household_id)
    member = service.add_member(db, household.id, body.login, request.app.state.clock())
    return MemberCreated(membership_id=member.id)


@router.delete('/admin/households/{household_id}/members/{membership_id}', status_code=204, dependencies=[Depends(require_origin)])
def admin_remove_member(household_id: UUID, membership_id: UUID, request: Request, db: Session = Depends(get_db, scope='function')):
    household = service.lock_household(db, household_id)
    service.remove_member(db, household.id, membership_id, request.app.state.clock())

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, LargeBinary, String, UniqueConstraint, false, text
from sqlalchemy.orm import Mapped, mapped_column
from app.core.models import Base, RecordMixin as IdentityMixin

from app.core.clock import utc_now


class User(IdentityMixin, Base):
    __tablename__ = 'users'
    login_normalized: Mapped[str] = mapped_column(String(200), unique=True)
    ui_language: Mapped[str] = mapped_column(String(2), default='en', server_default='en')
    # Set only for the two people of the demo household; the partner votes by itself.
    demo: Mapped[str | None] = mapped_column(String(10), unique=True)
    __table_args__ = (CheckConstraint("ui_language IN ('de', 'en')", name='user_ui_language'),
                      CheckConstraint("demo IN ('person', 'partner')", name='user_demo_role'))
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Installation(Base):
    """The single row of settings that apply to everyone."""
    __tablename__ = 'installation'
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    default_language: Mapped[str] = mapped_column(String(2))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint('id = 1', name='installation_single_row'),
        CheckConstraint("default_language IN ('de', 'en')", name='installation_default_language'),
    )


class UserAvatar(IdentityMixin, Base):
    """How a user is shown. A missing row means the default color without a picture."""
    __tablename__ = 'user_avatars'
    user_id: Mapped[UUID] = mapped_column(ForeignKey('users.id'), unique=True)
    color: Mapped[str] = mapped_column(String(10), default='orange', server_default='orange')
    # Changes with every upload, so a picture address never shows an older picture.
    picture_id: Mapped[UUID | None]
    picture: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    __table_args__ = (
        CheckConstraint("color IN ('green', 'teal', 'blue', 'purple', 'pink', 'red', 'orange', 'gray')", name='avatar_color'),
        CheckConstraint('(picture_id IS NULL) = (picture IS NULL)', name='avatar_picture_complete'),
    )


class Household(IdentityMixin, Base):
    __tablename__ = 'households'
    name: Mapped[str] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(100), default='Europe/Berlin')
    # At most one household is the disposable demo.
    demo: Mapped[bool] = mapped_column(default=False, server_default=false())
    __table_args__ = (Index('uq_household_demo', 'demo', unique=True, postgresql_where=text('demo')),)


class Membership(IdentityMixin, Base):
    __tablename__ = 'memberships'
    household_id: Mapped[UUID] = mapped_column(ForeignKey('households.id'))
    user_id: Mapped[UUID] = mapped_column(ForeignKey('users.id'))
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint('left_at IS NULL OR left_at >= joined_at', name='membership_dates'),
        UniqueConstraint('household_id', 'id', name='uq_membership_household_id'),
        Index('ix_memberships_user_id', 'user_id'),
        Index('uq_active_membership', 'household_id', 'user_id', unique=True,
              postgresql_where=text('left_at IS NULL')),
    )


class LoginSession(IdentityMixin, Base):
    __tablename__ = 'sessions'
    user_id: Mapped[UUID] = mapped_column(ForeignKey('users.id'), index=True)
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(100))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

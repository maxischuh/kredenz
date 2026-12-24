from datetime import date
from uuid import UUID
from sqlalchemy import CheckConstraint, Date, ForeignKeyConstraint, Integer, String, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column
from app.core.models import Base, RecordMixin


class Round(RecordMixin, Base):
    __tablename__ = 'rounds'
    household_id: Mapped[UUID] = mapped_column()
    week_start: Mapped[date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(String(10), default='open')
    __table_args__ = (
        ForeignKeyConstraint(['household_id'], ['households.id']),
        UniqueConstraint('household_id','id',name='uq_round_household_id'),
        UniqueConstraint('household_id','week_start',name='uq_round_week'),
        CheckConstraint("state IN ('draft','open','closed')",name='round_valid_state'),
        CheckConstraint('EXTRACT(ISODOW FROM week_start) = 1',name='round_monday'),
    )


class RoundMember(RecordMixin, Base):
    __tablename__ = 'round_members'
    household_id: Mapped[UUID] = mapped_column()
    round_id: Mapped[UUID] = mapped_column()
    membership_id: Mapped[UUID] = mapped_column()
    active: Mapped[bool] = mapped_column(default=True)
    __table_args__ = (
        ForeignKeyConstraint(['household_id','round_id'], ['rounds.household_id','rounds.id']),
        ForeignKeyConstraint(['household_id','membership_id'], ['memberships.household_id','memberships.id']),
        UniqueConstraint('household_id','round_id','membership_id',name='uq_round_member'),
    )


class RoundRecipe(RecordMixin, Base):
    __tablename__ = 'round_recipes'
    household_id: Mapped[UUID] = mapped_column()
    round_id: Mapped[UUID] = mapped_column()
    recipe_id: Mapped[UUID] = mapped_column()
    version_id: Mapped[UUID] = mapped_column()
    # What the dish is voted on for, and where it lies in the deck.
    dish_type: Mapped[str] = mapped_column(String(10))
    position: Mapped[int] = mapped_column(Integer)
    # Somebody asked for this dish instead of waiting for its card.
    wished: Mapped[bool] = mapped_column(default=False, server_default=false())
    __table_args__ = (
        ForeignKeyConstraint(['household_id','round_id'], ['rounds.household_id','rounds.id']),
        ForeignKeyConstraint(['household_id','recipe_id','version_id'], ['recipe_versions.household_id','recipe_versions.recipe_id','recipe_versions.id']),
        UniqueConstraint('household_id','round_id','recipe_id',name='uq_round_recipe'),
    )


class Vote(RecordMixin, Base):
    __tablename__ = 'votes'
    household_id: Mapped[UUID] = mapped_column()
    round_id: Mapped[UUID] = mapped_column()
    membership_id: Mapped[UUID] = mapped_column()
    recipe_id: Mapped[UUID] = mapped_column()
    choice: Mapped[str] = mapped_column(String(10))
    __table_args__ = (
        ForeignKeyConstraint(['household_id','round_id','membership_id'], ['round_members.household_id','round_members.round_id','round_members.membership_id']),
        ForeignKeyConstraint(['household_id','round_id','recipe_id'], ['round_recipes.household_id','round_recipes.round_id','round_recipes.recipe_id']),
        UniqueConstraint('household_id','round_id','membership_id','recipe_id',name='uq_vote'),
        CheckConstraint("choice IN ('yes','favorite','maybe','no')",name='vote_valid_choice'),
    )

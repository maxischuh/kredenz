from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKeyConstraint, Index, Integer, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.models import Base, RecordMixin


class Plan(RecordMixin,Base):
    __tablename__='plans'
    household_id:Mapped[UUID]=mapped_column()
    week_start:Mapped[date]=mapped_column(Date)
    variant:Mapped[str]=mapped_column(String(50),default='manual')
    state:Mapped[str]=mapped_column(String(20),default='draft')
    input_revision:Mapped[int]=mapped_column(Integer,default=1)
    based_on_plan_id:Mapped[UUID|None]=mapped_column()
    round_id:Mapped[UUID|None]=mapped_column()
    confirmed_snapshot:Mapped[dict|None]=mapped_column(JSONB)
    __table_args__=(
        ForeignKeyConstraint(['household_id'],['households.id']),
        UniqueConstraint('household_id','id',name='uq_plan_household_id'),
        ForeignKeyConstraint(['household_id','based_on_plan_id'],['plans.household_id','plans.id']),
        ForeignKeyConstraint(['household_id','round_id'],['rounds.household_id','rounds.id']),
        CheckConstraint("state IN ('draft','confirmed','superseded')",name='plan_valid_state'),
        CheckConstraint('input_revision > 0',name='plan_positive_input_revision'),
        CheckConstraint('EXTRACT(ISODOW FROM week_start) = 1',name='plan_monday'),
        Index('uq_confirmed_plan_week','household_id','week_start',unique=True,postgresql_where=text("state = 'confirmed'")),
        Index('ix_plan_household_week','household_id','week_start'),
    )


class Production(RecordMixin,Base):
    __tablename__='productions'
    household_id:Mapped[UUID]=mapped_column()
    recipe_version_id:Mapped[UUID|None]=mapped_column()
    manual_title:Mapped[str|None]=mapped_column(Text)
    planned_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
    yield_portions:Mapped[Decimal]=mapped_column(Numeric(14,4))
    actual_portions:Mapped[Decimal|None]=mapped_column(Numeric(14,4))
    __table_args__=(
        ForeignKeyConstraint(['household_id'],['households.id']),
        ForeignKeyConstraint(['household_id','recipe_version_id'],['recipe_versions.household_id','recipe_versions.id']),
        UniqueConstraint('household_id','id',name='uq_production_household_id'),
        UniqueConstraint('household_id','id','recipe_version_id',name='uq_production_recipe'),
        CheckConstraint('yield_portions > 0 AND (actual_portions IS NULL OR actual_portions >= 0)',name='production_valid_yield'),
        CheckConstraint('(recipe_version_id IS NOT NULL AND manual_title IS NULL) OR (recipe_version_id IS NULL AND manual_title IS NOT NULL)',name='production_one_source'),
    )


class MealEvent(RecordMixin,Base):
    __tablename__='meal_events'
    household_id:Mapped[UUID]=mapped_column()
    __table_args__=(
        ForeignKeyConstraint(['household_id'],['households.id']),
        UniqueConstraint('household_id','id',name='uq_meal_event_household_id'),
    )


class PlannedMeal(RecordMixin,Base):
    __tablename__='meals'
    event_id:Mapped[UUID]=mapped_column()
    household_id:Mapped[UUID]=mapped_column()
    plan_id:Mapped[UUID]=mapped_column()
    local_date:Mapped[date]=mapped_column(Date)
    slot:Mapped[str]=mapped_column(String(80))
    recipe_version_id:Mapped[UUID|None]=mapped_column()
    manual_title:Mapped[str|None]=mapped_column(Text)
    locked:Mapped[bool]=mapped_column(default=False)
    production_id:Mapped[UUID]=mapped_column()
    __table_args__=(
        ForeignKeyConstraint(['household_id','plan_id'],['plans.household_id','plans.id']),
        ForeignKeyConstraint(['household_id','event_id'],['meal_events.household_id','meal_events.id'],name='fk_meal_event_household'),
        UniqueConstraint('household_id','plan_id','event_id',name='uq_plan_meal_event'),
        ForeignKeyConstraint(['household_id','production_id'],['productions.household_id','productions.id']),
        ForeignKeyConstraint(['household_id','production_id','recipe_version_id'],['productions.household_id','productions.id','productions.recipe_version_id']),
        ForeignKeyConstraint(['household_id','recipe_version_id'],['recipe_versions.household_id','recipe_versions.id']),
        UniqueConstraint('household_id','id',name='uq_meal_household_id'),
        Index('ix_meal_household_plan','household_id','plan_id'),
        Index('ix_meal_household_production','household_id','production_id'),
        CheckConstraint('(recipe_version_id IS NOT NULL AND manual_title IS NULL) OR (recipe_version_id IS NULL AND manual_title IS NOT NULL)',name='meal_one_source'),
    )


class MealDiner(RecordMixin,Base):
    __tablename__='diners'
    household_id:Mapped[UUID]=mapped_column()
    meal_id:Mapped[UUID]=mapped_column()
    membership_id:Mapped[UUID|None]=mapped_column()
    guest_key:Mapped[str|None]=mapped_column(String(100))
    portions:Mapped[Decimal]=mapped_column(Numeric(14,4))
    __table_args__=(
        ForeignKeyConstraint(['household_id','meal_id'],['meals.household_id','meals.id']),
        ForeignKeyConstraint(['household_id','membership_id'],['memberships.household_id','memberships.id']),
        UniqueConstraint('household_id','meal_id','membership_id',name='uq_diner_member'),
        UniqueConstraint('household_id','meal_id','guest_key',name='uq_diner_guest'),
        CheckConstraint('portions > 0',name='diner_positive_portions'),
        CheckConstraint('(membership_id IS NOT NULL AND guest_key IS NULL) OR (membership_id IS NULL AND guest_key IS NOT NULL)',name='diner_one_identity'),
    )


class PlanTiming(RecordMixin, Base):
    __tablename__ = 'plan_timing'
    household_id: Mapped[UUID] = mapped_column()
    plan_id: Mapped[UUID] = mapped_column()
    plan_revision: Mapped[int] = mapped_column()
    settings: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'plan_id'], ['plans.household_id', 'plans.id']),
        UniqueConstraint('household_id', 'plan_id', name='uq_plan_timing_plan'),
        CheckConstraint('plan_revision > 0', name='timing_positive_plan_revision'),
    )


class WeekNeeds(RecordMixin, Base):
    """How much a normal week needs. Drives deck size and automatic week filling."""
    __tablename__ = 'week_needs'
    household_id: Mapped[UUID] = mapped_column()
    # Portions for the whole household per meal; null follows the number of members.
    lunch_portions: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    dinner_portions: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    mains: Mapped[int] = mapped_column(Integer)
    sides: Mapped[int] = mapped_column(Integer, server_default='0')
    breakfasts: Mapped[int] = mapped_column(Integer)
    snacks: Mapped[int] = mapped_column(Integer)
    desserts: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        ForeignKeyConstraint(['household_id'], ['households.id']),
        UniqueConstraint('household_id', name='uq_week_needs_household'),
        CheckConstraint('mains BETWEEN 0 AND 7 AND breakfasts BETWEEN 0 AND 7 AND snacks BETWEEN 0 AND 7 AND desserts BETWEEN 0 AND 7 AND sides BETWEEN 0 AND 7', name='week_needs_counts'),
        CheckConstraint('(lunch_portions IS NULL OR lunch_portions >= 0) AND (dinner_portions IS NULL OR dinner_portions >= 0)', name='week_needs_portions'),
    )

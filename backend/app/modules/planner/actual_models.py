"""Immutable physical cooking records and separately revisioned remaining food."""
from datetime import datetime
from decimal import Decimal
from uuid import UUID
from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, Numeric, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.models import Base, RecordMixin


class CookingBatch(RecordMixin, Base):
    __tablename__ = 'cooking_batches'
    household_id: Mapped[UUID] = mapped_column()
    actor_membership_id: Mapped[UUID] = mapped_column()
    production_id: Mapped[UUID | None] = mapped_column()
    component_version_id: Mapped[UUID | None] = mapped_column()
    output_food_id: Mapped[UUID | None] = mapped_column()
    output_lot_id: Mapped[UUID | None] = mapped_column()
    actual_quantity: Mapped[Decimal] = mapped_column(Numeric(14,4))
    unit: Mapped[str] = mapped_column()
    prepared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    input_snapshot: Mapped[list] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(['household_id','actor_membership_id'],['memberships.household_id','memberships.id']),
        ForeignKeyConstraint(['household_id','production_id'],['productions.household_id','productions.id']),
        ForeignKeyConstraint(['household_id','component_version_id'],['component_versions.household_id','component_versions.id']),
        ForeignKeyConstraint(['household_id','output_food_id'],['finished_food.household_id','finished_food.id'],name='fk_cooking_batch_output_food',use_alter=True),
        ForeignKeyConstraint(['household_id','output_lot_id'],['lots.household_id','lots.id'],name='fk_cooking_batch_output_lot'),
        UniqueConstraint('household_id','output_food_id',name='uq_cooking_batch_output_food'),
        UniqueConstraint('household_id','output_lot_id',name='uq_cooking_batch_output_lot'),
        UniqueConstraint('household_id','id',name='uq_cooking_batch_household'),
        CheckConstraint('(production_id IS NOT NULL) <> (component_version_id IS NOT NULL)',name='cooking_batch_one_identity'),
        CheckConstraint('(output_food_id IS NULL OR (production_id IS NOT NULL AND output_lot_id IS NULL)) AND (output_lot_id IS NULL OR (component_version_id IS NOT NULL AND output_food_id IS NULL))',name='cooking_batch_output_kind'),
        CheckConstraint('actual_quantity >= 0 AND prepared_at <= completed_at',name='cooking_batch_valid_actual'),
    )


class CookingInput(RecordMixin, Base):
    __tablename__ = 'cooking_inputs'
    household_id: Mapped[UUID] = mapped_column()
    batch_id: Mapped[UUID] = mapped_column()
    lot_id: Mapped[UUID] = mapped_column()
    quantity: Mapped[Decimal] = mapped_column(Numeric(14,4))
    __table_args__ = (
        ForeignKeyConstraint(['household_id','batch_id'],['cooking_batches.household_id','cooking_batches.id']),
        ForeignKeyConstraint(['household_id','lot_id'],['lots.household_id','lots.id']),
        UniqueConstraint('household_id','batch_id','lot_id',name='uq_cooking_input_lot'),
        CheckConstraint('quantity > 0',name='cooking_input_positive'),
    )


class FinishedFood(RecordMixin, Base):
    __tablename__ = 'finished_food'
    household_id: Mapped[UUID] = mapped_column()
    batch_id: Mapped[UUID] = mapped_column()
    production_id: Mapped[UUID] = mapped_column()
    quantity: Mapped[Decimal] = mapped_column(Numeric(14,4))
    status: Mapped[str] = mapped_column(default='available')
    history: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(['household_id','batch_id'],['cooking_batches.household_id','cooking_batches.id']),
        ForeignKeyConstraint(['household_id','production_id'],['productions.household_id','productions.id']),
        UniqueConstraint('household_id','id',name='uq_finished_food_household'),
        UniqueConstraint('household_id','batch_id',name='uq_finished_food_batch'),
        CheckConstraint('quantity >= 0',name='finished_food_nonnegative'),
        CheckConstraint("status IN ('available','consumed','discarded','quarantined')",name='finished_food_status'),
    )


class MealOutcome(RecordMixin, Base):
    __tablename__ = 'meal_outcomes'
    household_id: Mapped[UUID] = mapped_column()
    event_id: Mapped[UUID] = mapped_column()
    closed: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        ForeignKeyConstraint(['household_id','event_id'],['meal_events.household_id','meal_events.id']),
        UniqueConstraint('household_id','event_id',name='uq_meal_outcome_event'),
    )


class MealConsumption(RecordMixin, Base):
    __tablename__ = 'meal_consumption'
    household_id: Mapped[UUID] = mapped_column()
    event_id: Mapped[UUID] = mapped_column()
    food_id: Mapped[UUID] = mapped_column()
    actor_membership_id: Mapped[UUID] = mapped_column()
    quantity: Mapped[Decimal] = mapped_column(Numeric(14,4))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    snapshot: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(['household_id','event_id'],['meal_events.household_id','meal_events.id']),
        ForeignKeyConstraint(['household_id','food_id'],['finished_food.household_id','finished_food.id']),
        ForeignKeyConstraint(['household_id','actor_membership_id'],['memberships.household_id','memberships.id']),
        CheckConstraint('quantity > 0',name='meal_consumption_positive'),
    )


class FoodChange(RecordMixin, Base):
    __tablename__ = 'food_changes'
    household_id: Mapped[UUID] = mapped_column()
    food_id: Mapped[UUID] = mapped_column()
    actor_membership_id: Mapped[UUID] = mapped_column()
    food_revision: Mapped[int] = mapped_column()
    action: Mapped[str] = mapped_column()
    reason: Mapped[str] = mapped_column()
    before_snapshot: Mapped[dict] = mapped_column(JSONB)
    after_snapshot: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        UniqueConstraint('household_id','food_id','food_revision',name='uq_food_change_revision'),
        CheckConstraint('food_revision > 0',name='food_change_positive_revision'),
        CheckConstraint("action IN ('storage','quarantine','release','discard')",name='food_change_valid_action'),
        ForeignKeyConstraint(['household_id','food_id'],['finished_food.household_id','finished_food.id']),
        ForeignKeyConstraint(['household_id','actor_membership_id'],['memberships.household_id','memberships.id']),
    )


class OutputPlacement(RecordMixin, Base):
    __tablename__ = 'output_placements'
    household_id: Mapped[UUID] = mapped_column()
    batch_id: Mapped[UUID] = mapped_column()
    storage_id: Mapped[UUID | None] = mapped_column()
    space_quantity: Mapped[Decimal | None] = mapped_column(Numeric(14,4))
    unit: Mapped[str | None] = mapped_column()
    state: Mapped[str | None] = mapped_column()
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reviewed_quantity: Mapped[Decimal] = mapped_column(Numeric(14,4))
    quantity_mode: Mapped[str] = mapped_column(default='fixed')
    not_required_confirmed: Mapped[bool] = mapped_column(default=False)
    reviewed: Mapped[bool] = mapped_column(default=False)
    rule_source: Mapped[str] = mapped_column()
    __table_args__ = (
        ForeignKeyConstraint(['household_id','batch_id'],['cooking_batches.household_id','cooking_batches.id']),
        ForeignKeyConstraint(['household_id','storage_id'],['kitchen_storage.household_id','kitchen_storage.id']),
        UniqueConstraint('household_id','id',name='uq_output_placement_household'),
        UniqueConstraint('household_id','batch_id',name='uq_output_placement_batch'),
        CheckConstraint('reviewed_quantity > 0 AND (space_quantity IS NULL OR space_quantity > 0)',name='output_placement_positive'),
        CheckConstraint("quantity_mode IN ('fixed','linear_remaining')",name='output_placement_mode'),
        CheckConstraint("state IS NULL OR state IN ('ambient','chilled','frozen')",name='output_placement_state'),
        CheckConstraint('(storage_id IS NULL) = (space_quantity IS NULL) AND (space_quantity IS NULL) = (unit IS NULL) AND (unit IS NULL) = (state IS NULL)',name='output_placement_complete_location'),
        CheckConstraint('NOT not_required_confirmed OR storage_id IS NULL',name='output_placement_exemption'),
    )


class PlacementChange(RecordMixin, Base):
    __tablename__ = 'placement_changes'
    household_id: Mapped[UUID] = mapped_column()
    placement_id: Mapped[UUID] = mapped_column()
    actor_membership_id: Mapped[UUID] = mapped_column()
    placement_revision: Mapped[int] = mapped_column()
    before_snapshot: Mapped[dict | None] = mapped_column(JSONB)
    after_snapshot: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(['household_id','placement_id'],['output_placements.household_id','output_placements.id']),
        ForeignKeyConstraint(['household_id','actor_membership_id'],['memberships.household_id','memberships.id']),
        UniqueConstraint('household_id','placement_id','placement_revision',name='uq_placement_change_revision'),
        CheckConstraint('placement_revision > 0',name='placement_change_positive_revision'),
    )

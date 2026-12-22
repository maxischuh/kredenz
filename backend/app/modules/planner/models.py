"""Pinned unchecked variant results; applying one creates or updates a draft."""
from uuid import UUID
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.models import Base, RecordMixin


class PlanVariant(RecordMixin, Base):
    __tablename__ = 'plan_variants'
    household_id: Mapped[UUID] = mapped_column()
    plan_id: Mapped[UUID] = mapped_column()
    source_revision: Mapped[int] = mapped_column(Integer)
    input_digest: Mapped[str] = mapped_column(String(64))
    mode: Mapped[str] = mapped_column(String(20))
    request_input: Mapped[dict] = mapped_column(JSONB)
    result: Mapped[dict] = mapped_column(JSONB)
    meal_inputs: Mapped[list] = mapped_column(JSONB)
    applied_plan_id: Mapped[UUID | None] = mapped_column()
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'plan_id'], ['plans.household_id', 'plans.id']),
        ForeignKeyConstraint(['household_id', 'applied_plan_id'], ['plans.household_id', 'plans.id']),
        UniqueConstraint('household_id', 'id', name='uq_plan_variant_household_id'),
        CheckConstraint('source_revision > 0', name='variant_positive_source_revision'),
        CheckConstraint("mode IN ('balanced','diverse','efficient','quick')", name='variant_valid_mode'),
    )

# Register the independent cooking facts with shared metadata.
from . import cooking_models as cooking_models
from . import actual_models as actual_models

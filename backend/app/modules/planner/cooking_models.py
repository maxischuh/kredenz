"""Revisioned kitchen resources, independent cooks and reviewed recipe workflows."""
from uuid import UUID
from sqlalchemy import Boolean, CheckConstraint, ForeignKeyConstraint, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from decimal import Decimal
from app.core.models import Base, RecordMixin


class KitchenResource(RecordMixin, Base):
    __tablename__ = 'kitchen_resources'
    household_id: Mapped[UUID] = mapped_column()
    name: Mapped[str] = mapped_column(String(200))
    capacity: Mapped[int] = mapped_column()
    windows: Mapped[list | None] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(['household_id'], ['households.id']),
        UniqueConstraint('household_id', 'id', name='uq_kitchen_resource_household_id'),
        CheckConstraint('capacity > 0', name='kitchen_resource_positive_capacity'),
    )


class CookAvailability(RecordMixin, Base):
    __tablename__ = 'cook_availability'
    household_id: Mapped[UUID] = mapped_column()
    membership_id: Mapped[UUID | None] = mapped_column()
    guest_key: Mapped[str | None] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(200))
    windows: Mapped[list] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(['household_id'], ['households.id']),
        ForeignKeyConstraint(['household_id', 'membership_id'], ['memberships.household_id', 'memberships.id']),
        UniqueConstraint('household_id', 'id', name='uq_cook_availability_household_id'),
        UniqueConstraint('household_id', 'membership_id', name='uq_cook_availability_member'),
        UniqueConstraint('household_id', 'guest_key', name='uq_cook_availability_guest'),
        CheckConstraint('(membership_id IS NOT NULL) <> (guest_key IS NOT NULL)', name='cook_one_identity'),
    )


class RecipeWorkflow(RecordMixin, Base):
    __tablename__ = 'recipe_workflows'
    household_id: Mapped[UUID] = mapped_column()
    recipe_version_id: Mapped[UUID] = mapped_column()
    source_digest: Mapped[str] = mapped_column(String(64), default='', server_default='')
    batch_servings: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    reviewed: Mapped[bool] = mapped_column(Boolean)
    rule_source: Mapped[str] = mapped_column(Text)
    cuisines: Mapped[list] = mapped_column(JSONB)
    allergens: Mapped[list] = mapped_column(JSONB)
    allergens_reviewed: Mapped[bool] = mapped_column(Boolean)
    steps: Mapped[list] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'recipe_version_id'], ['recipe_versions.household_id', 'recipe_versions.id']),
        UniqueConstraint('household_id', 'id', name='uq_recipe_workflow_household_id'),
        UniqueConstraint('household_id', 'recipe_version_id', name='uq_recipe_workflow_version'),
        CheckConstraint('batch_servings > 0', name='workflow_positive_batch_servings'),
    )


class WorkflowResource(RecordMixin, Base):
    """Protect resource references nested in a reviewed step snapshot."""
    __tablename__ = 'workflow_resources'
    household_id: Mapped[UUID] = mapped_column()
    workflow_id: Mapped[UUID] = mapped_column()
    resource_id: Mapped[UUID] = mapped_column()
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'workflow_id'], ['recipe_workflows.household_id', 'recipe_workflows.id']),
        ForeignKeyConstraint(['household_id', 'resource_id'], ['kitchen_resources.household_id', 'kitchen_resources.id']),
        UniqueConstraint('household_id', 'workflow_id', 'resource_id', name='uq_workflow_resource'),
    )


from app.modules.plans.models import PlanTiming as PlanTiming


class KitchenStorage(RecordMixin, Base):
    __tablename__ = 'kitchen_storage'
    states: Mapped[list] = mapped_column(JSONB, default=list, server_default='[]')
    capabilities_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, server_default='false')
    capabilities_rule_source: Mapped[str] = mapped_column(Text, default='', server_default='')
    household_id: Mapped[UUID] = mapped_column()
    name: Mapped[str] = mapped_column(String(200))
    capacity: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    unit: Mapped[str] = mapped_column(String(20))
    confirmed: Mapped[bool] = mapped_column(Boolean)
    __table_args__ = (
        ForeignKeyConstraint(['household_id'], ['households.id']),
        UniqueConstraint('household_id','id', name='uq_kitchen_storage_household_id'),
        CheckConstraint('capacity IS NULL OR capacity > 0', name='storage_positive_capacity'),
    )


class DinerRequirement(RecordMixin, Base):
    __tablename__ = 'diner_requirements'
    household_id: Mapped[UUID] = mapped_column()
    membership_id: Mapped[UUID | None] = mapped_column()
    guest_key: Mapped[str | None] = mapped_column(String(100))
    excluded_allergens: Mapped[list] = mapped_column(JSONB)
    reviewed: Mapped[bool] = mapped_column(Boolean)
    __table_args__ = (
        ForeignKeyConstraint(['household_id'], ['households.id']),
        ForeignKeyConstraint(['household_id','membership_id'], ['memberships.household_id','memberships.id']),
        UniqueConstraint('household_id','membership_id', name='uq_diner_requirements_member'),
        UniqueConstraint('household_id','guest_key', name='uq_diner_requirements_guest'),
        CheckConstraint('(membership_id IS NOT NULL) <> (guest_key IS NOT NULL)', name='requirements_one_diner'),
    )


class CookingRelease(RecordMixin, Base):
    __tablename__ = 'cooking_releases'
    household_id: Mapped[UUID] = mapped_column()
    plan_id: Mapped[UUID] = mapped_column()
    actor_membership_id: Mapped[UUID] = mapped_column()
    sequence: Mapped[int] = mapped_column()
    input_digest: Mapped[str] = mapped_column(String(64))
    request_digest: Mapped[str] = mapped_column(String(64))
    schedule_snapshot: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(['household_id','plan_id'], ['plans.household_id','plans.id']),
        ForeignKeyConstraint(['household_id','actor_membership_id'], ['memberships.household_id','memberships.id']),
        UniqueConstraint('household_id','plan_id','input_digest', name='uq_cooking_release_inputs'),
        UniqueConstraint('household_id','plan_id','sequence', name='uq_cooking_release_sequence'),
        CheckConstraint('sequence > 0', name='release_positive_sequence'),
    )


class KitchenAllergen(RecordMixin, Base):
    __tablename__ = 'kitchen_allergens'
    household_id: Mapped[UUID] = mapped_column()
    name: Mapped[str] = mapped_column(String(200))
    __table_args__ = (
        ForeignKeyConstraint(['household_id'], ['households.id']),
        UniqueConstraint('household_id','id', name='uq_kitchen_allergen_household_id'),
        UniqueConstraint('household_id','name', name='uq_kitchen_allergen_name'),
    )


class ComponentWorkflow(RecordMixin, Base):
    """Reviewed preparation of one immutable component version, shared by every recipe that uses it."""
    __tablename__ = 'component_workflows'
    household_id: Mapped[UUID] = mapped_column()
    component_version_id: Mapped[UUID] = mapped_column()
    source_digest: Mapped[str] = mapped_column(String(64))
    reviewed: Mapped[bool] = mapped_column(Boolean)
    rule_source: Mapped[str] = mapped_column(Text)
    prepared_step: Mapped[str] = mapped_column(String(100))
    deadline_policy: Mapped[str] = mapped_column(String(20))
    use_by_minutes: Mapped[int | None] = mapped_column()
    storage_not_required_confirmed: Mapped[bool] = mapped_column(Boolean)
    steps: Mapped[list] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'component_version_id'], ['component_versions.household_id', 'component_versions.id']),
        UniqueConstraint('household_id', 'id', name='uq_component_workflow_household_id'),
        UniqueConstraint('household_id', 'component_version_id', name='uq_component_workflow_version'),
        CheckConstraint("deadline_policy IN ('exclusive','not_required') AND ((deadline_policy = 'exclusive') = (use_by_minutes IS NOT NULL)) AND (use_by_minutes IS NULL OR use_by_minutes > 0)", name='component_workflow_deadline'),
    )

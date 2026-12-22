"""Household-private immutable component definitions and revisioned physical lots."""
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, RecordMixin


class Component(RecordMixin, Base):
    __tablename__ = 'components'
    household_id: Mapped[UUID] = mapped_column()
    name: Mapped[str] = mapped_column(Text)
    __table_args__ = (
        ForeignKeyConstraint(['household_id'], ['households.id']),
        UniqueConstraint('household_id', 'id', name='uq_component_household_id'),
    )


class ComponentVersion(RecordMixin, Base):
    __tablename__ = 'component_versions'
    household_id: Mapped[UUID] = mapped_column()
    component_id: Mapped[UUID] = mapped_column()
    output_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    unit: Mapped[str] = mapped_column(String(20))
    preparation_variant: Mapped[str] = mapped_column(String(200))
    allergens: Mapped[list] = mapped_column(JSONB, default=list)
    reuse_confirmed: Mapped[bool] = mapped_column(default=False)
    storage_notes: Mapped[str] = mapped_column(Text, default='')
    nutrient_retention: Mapped[dict] = mapped_column(JSONB, default=dict, server_default='{}')
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'component_id'], ['components.household_id', 'components.id']),
        UniqueConstraint('household_id', 'id', name='uq_component_version_household_id'),
        CheckConstraint('output_quantity > 0', name='component_positive_yield'),
        Index('ix_component_version_household_component', 'household_id', 'component_id'),
    )


class ComponentInput(RecordMixin, Base):
    __tablename__ = 'component_inputs'
    household_id: Mapped[UUID] = mapped_column()
    component_version_id: Mapped[UUID] = mapped_column()
    ingredient_id: Mapped[UUID | None] = mapped_column()
    raw_line: Mapped[str] = mapped_column(Text)
    purchase_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    edible_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    profile_id: Mapped[UUID | None] = mapped_column()
    edible_g: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    unit: Mapped[str | None] = mapped_column(String(20))
    confirmed: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'component_version_id'], ['component_versions.household_id', 'component_versions.id']),
        ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id']),
        ForeignKeyConstraint(['household_id', 'ingredient_id', 'profile_id'], ['nutrient_profiles.household_id', 'nutrient_profiles.ingredient_id', 'nutrient_profiles.id'], name='fk_component_input_profile'),
        CheckConstraint('(profile_id IS NULL OR ingredient_id IS NOT NULL) AND (edible_g IS NULL OR edible_g >= 0)', name='component_input_nutrition_pin'),
        CheckConstraint('(purchase_qty IS NULL OR purchase_qty >= 0) AND (edible_qty IS NULL OR edible_qty >= 0)', name='component_input_nonnegative'),
        CheckConstraint('(purchase_qty IS NULL) = (unit IS NULL)', name='component_input_unit_pair'),
        CheckConstraint('NOT confirmed OR (ingredient_id IS NOT NULL AND purchase_qty IS NOT NULL)', name='component_input_confirmation'),
        Index('ix_component_input_household_version', 'household_id', 'component_version_id'),
    )


class RecipeComponent(RecordMixin, Base):
    """A source line is explicitly replaced by one component use, never expanded twice."""
    __tablename__ = 'recipe_components'
    household_id: Mapped[UUID] = mapped_column()
    recipe_version_id: Mapped[UUID] = mapped_column()
    source_line_id: Mapped[UUID] = mapped_column()
    component_version_id: Mapped[UUID] = mapped_column()
    output_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    unit: Mapped[str] = mapped_column(String(20))
    confirmed: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'recipe_version_id'], ['recipe_versions.household_id', 'recipe_versions.id']),
        ForeignKeyConstraint(['household_id', 'recipe_version_id', 'source_line_id'], ['recipe_ingredients.household_id', 'recipe_ingredients.recipe_version_id', 'recipe_ingredients.id']),
        ForeignKeyConstraint(['household_id', 'component_version_id'], ['component_versions.household_id', 'component_versions.id']),
        UniqueConstraint('household_id', 'source_line_id', name='uq_recipe_component_line'),
        CheckConstraint('output_quantity > 0', name='recipe_component_positive_output'),
        Index('ix_recipe_component_household_version', 'household_id', 'recipe_version_id'),
    )


class IngredientConversion(RecordMixin, Base):
    __tablename__ = 'ingredient_conversions'
    household_id: Mapped[UUID] = mapped_column()
    ingredient_id: Mapped[UUID] = mapped_column()
    source_qty: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    source_unit: Mapped[str] = mapped_column(String(20))
    target_qty: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    target_unit: Mapped[str] = mapped_column(String(20))
    confirmed: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id']),
        UniqueConstraint('household_id', 'ingredient_id', name='uq_ingredient_conversion'),
        CheckConstraint('source_qty > 0 AND target_qty > 0 AND source_unit <> target_unit', name='conversion_valid_ratio'),
    )


class IngredientPerishability(RecordMixin, Base):
    """Reviewed household fact: how long a purchased ingredient may be used. Absence means unknown, never a default."""
    __tablename__ = 'ingredient_perishability'
    household_id: Mapped[UUID] = mapped_column()
    ingredient_id: Mapped[UUID] = mapped_column()
    perishable: Mapped[bool] = mapped_column()
    shelf_life_days: Mapped[int | None] = mapped_column()
    rule_source: Mapped[str] = mapped_column(Text)
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id']),
        UniqueConstraint('household_id', 'ingredient_id', name='uq_ingredient_perishability'),
        CheckConstraint('perishable = (shelf_life_days IS NOT NULL) AND (shelf_life_days IS NULL OR shelf_life_days > 0)', name='perishability_valid_shelf_life'),
        CheckConstraint("btrim(rule_source) <> ''", name='perishability_requires_source'),
    )


class Lot(RecordMixin, Base):
    __tablename__ = 'lots'
    household_id: Mapped[UUID] = mapped_column()
    ingredient_id: Mapped[UUID | None] = mapped_column()
    component_version_id: Mapped[UUID | None] = mapped_column()
    shopping_item_id: Mapped[UUID | None] = mapped_column()
    transferred_quantity: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    unit: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default='available')
    location: Mapped[str] = mapped_column(Text, default='')
    provenance: Mapped[dict] = mapped_column(JSONB, default=dict)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    prepared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cooled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    thawed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    use_by: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    best_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deadline_policy: Mapped[str] = mapped_column(String(20), default='unknown')
    rule_source: Mapped[str] = mapped_column(Text, default='')
    storage_confirmed: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        ForeignKeyConstraint(['household_id'], ['households.id']),
        ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id']),
        ForeignKeyConstraint(['household_id', 'component_version_id'], ['component_versions.household_id', 'component_versions.id']),
        ForeignKeyConstraint(['household_id', 'shopping_item_id'], ['shopping_items.household_id', 'shopping_items.id']),
        UniqueConstraint('household_id', 'id', name='uq_lot_household_id'),
        CheckConstraint('(ingredient_id IS NOT NULL) <> (component_version_id IS NOT NULL)', name='lot_one_identity'),
        CheckConstraint('quantity >= 0', name='lot_nonnegative_quantity'),
        CheckConstraint('(shopping_item_id IS NULL AND transferred_quantity IS NULL) OR (shopping_item_id IS NOT NULL AND transferred_quantity IS NOT NULL AND transferred_quantity >= 0)', name='lot_transfer_audit'),
        CheckConstraint("status IN ('available','consumed','discarded','quarantined')", name='lot_valid_status'),
        CheckConstraint("deadline_policy IN ('unknown','exclusive','not_required') AND ((deadline_policy = 'exclusive') = (use_by IS NOT NULL))", name='lot_valid_deadline'),
        Index('ix_lot_household_status', 'household_id', 'status'),
    )


class Allocation(RecordMixin, Base):
    __tablename__ = 'allocations'
    household_id: Mapped[UUID] = mapped_column()
    lot_id: Mapped[UUID] = mapped_column()
    production_id: Mapped[UUID] = mapped_column()
    need_key: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric())
    active: Mapped[bool] = mapped_column(default=True)
    manual: Mapped[bool] = mapped_column(default=False, server_default='false')
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'lot_id'], ['lots.household_id', 'lots.id']),
        ForeignKeyConstraint(['household_id', 'production_id'], ['productions.household_id', 'productions.id']),
        UniqueConstraint('household_id', 'lot_id', 'need_key', name='uq_allocation_lot_need'),
        CheckConstraint('quantity > 0', name='allocation_positive_quantity'),
        Index('ix_allocation_household_active', 'household_id', 'active'),
    )

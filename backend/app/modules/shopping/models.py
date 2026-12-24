"""A consolidated household list retains purchases across plan recalculations."""
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, RecordMixin


class Store(RecordMixin, Base):
    __tablename__ = 'stores'
    household_id: Mapped[UUID] = mapped_column()
    name: Mapped[str] = mapped_column(Text)
    __table_args__ = (
        ForeignKeyConstraint(['household_id'], ['households.id']),
        UniqueConstraint('household_id', 'id', name='uq_store_household_id'),
    )


class Section(RecordMixin, Base):
    __tablename__ = 'sections'
    household_id: Mapped[UUID] = mapped_column()
    store_id: Mapped[UUID] = mapped_column()
    code: Mapped[str] = mapped_column(String(60))
    label: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'store_id'], ['stores.household_id', 'stores.id']),
        UniqueConstraint('household_id', 'store_id', 'id', name='uq_section_store_id'),
        UniqueConstraint('household_id', 'store_id', 'code', name='uq_section_store_code'),
        CheckConstraint('sort_order >= 0', name='section_nonnegative_order'),
    )


class ProductLocation(RecordMixin, Base):
    __tablename__ = 'product_locations'
    household_id: Mapped[UUID] = mapped_column()
    store_id: Mapped[UUID] = mapped_column()
    ingredient_id: Mapped[UUID] = mapped_column()
    section_id: Mapped[UUID | None] = mapped_column()
    package_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    package_unit: Mapped[str | None] = mapped_column(String(20))
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'store_id'], ['stores.household_id', 'stores.id']),
        ForeignKeyConstraint(['household_id', 'store_id', 'section_id'], ['sections.household_id', 'sections.store_id', 'sections.id']),
        ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id']),
        UniqueConstraint('household_id', 'store_id', 'ingredient_id', name='uq_product_location'),
        CheckConstraint('(package_qty IS NULL) = (package_unit IS NULL) AND (package_qty IS NULL OR package_qty > 0)', name='product_valid_package'),
    )


class ShoppingList(RecordMixin, Base):
    __tablename__ = 'shopping_lists'
    household_id: Mapped[UUID] = mapped_column()
    store_id: Mapped[UUID | None] = mapped_column()
    input_digest: Mapped[str] = mapped_column(String(64))
    conflicts: Mapped[list] = mapped_column(JSONB, default=list)
    component_summary: Mapped[list] = mapped_column(JSONB, default=list)
    production_ids: Mapped[list] = mapped_column(JSONB, default=list)
    __table_args__ = (
        ForeignKeyConstraint(['household_id'], ['households.id']),
        ForeignKeyConstraint(['household_id', 'store_id'], ['stores.household_id', 'stores.id'], name='fk_shopping_list_store'),
        UniqueConstraint('household_id', name='uq_shopping_list_household'),
        UniqueConstraint('household_id', 'id', name='uq_shopping_list_household_id'),
    )


class ShoppingItem(RecordMixin, Base):
    __tablename__ = 'shopping_items'
    household_id: Mapped[UUID] = mapped_column()
    list_id: Mapped[UUID] = mapped_column()
    ingredient_id: Mapped[UUID | None] = mapped_column()
    identity_key: Mapped[str] = mapped_column(String(200))
    label: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(80))
    unit: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(50), default='miscellaneous')
    required_qty: Mapped[Decimal] = mapped_column(Numeric())
    purchase_qty: Mapped[Decimal] = mapped_column(Numeric())
    purchased_qty: Mapped[Decimal] = mapped_column(Numeric(), default=0)
    stock_qty: Mapped[Decimal] = mapped_column(Numeric(), default=0)
    checked: Mapped[bool] = mapped_column(default=False)
    manual: Mapped[bool] = mapped_column(default=False)
    active: Mapped[bool] = mapped_column(default=True)
    # Who recorded the current purchase; kept when that person leaves the household.
    purchased_by: Mapped[UUID | None] = mapped_column()
    production_ids: Mapped[list] = mapped_column(JSONB, default=list)
    recipe_ids: Mapped[list] = mapped_column(JSONB, default=list)
    __table_args__ = (
        ForeignKeyConstraint(['household_id', 'list_id'], ['shopping_lists.household_id', 'shopping_lists.id']),
        ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id']),
        ForeignKeyConstraint(['purchased_by'], ['users.id'], name='fk_shopping_item_buyer'),
        UniqueConstraint('household_id', 'id', name='uq_shopping_item_household_id'),
        UniqueConstraint('household_id', 'list_id', 'identity_key', name='uq_shopping_item_identity'),
        CheckConstraint('required_qty >= 0 AND purchase_qty >= 0 AND purchased_qty >= 0 AND stock_qty >= 0', name='shopping_nonnegative_quantities'),
        CheckConstraint('manual OR ingredient_id IS NOT NULL', name='shopping_generated_identity'),
        Index('ix_shopping_item_household_list', 'household_id', 'list_id'),
    )


class Operation(RecordMixin, Base):
    __tablename__ = 'operations'
    actor_id: Mapped[UUID] = mapped_column()
    household_id: Mapped[UUID] = mapped_column()
    item_id: Mapped[UUID | None] = mapped_column()
    kind: Mapped[str] = mapped_column(String(30), default='shopping_check', server_default='shopping_check')
    client_operation_id: Mapped[UUID] = mapped_column()
    request_digest: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(['actor_id'], ['users.id']),
        ForeignKeyConstraint(['household_id'], ['households.id']),
        CheckConstraint("(kind IN ('shopping_check','shopping_manual') AND item_id IS NOT NULL) OR (kind IN ('cooking_batch','meal_consumption','meal_outcome','food_update','output_placement') AND item_id IS NULL)", name='operation_kind_target'),
        ForeignKeyConstraint(['household_id', 'item_id'], ['shopping_items.household_id', 'shopping_items.id']),
        UniqueConstraint('actor_id', 'client_operation_id', name='uq_operation_actor_client'),
    )

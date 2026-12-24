from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.modules.inventory.schemas import Category, Name, Unit
from app.modules.nutrition.schemas import PositiveMass, StrictBody


class SectionEdit(StrictBody):
    id: UUID | None = None
    label: Name | None = None


class StoreCreate(StrictBody):
    name: Name


class StorePatch(StoreCreate):
    expected_revision: int = Field(ge=1, strict=True)
    sections: list[SectionEdit] = Field(min_length=8, max_length=100)


class ProductLocationBody(StrictBody):
    expected_revision: int = Field(ge=0, strict=True)
    section_id: UUID | None = None
    package_qty: PositiveMass | None = None
    package_unit: Unit | None = None

    @model_validator(mode='after')
    def package(self):
        if (self.package_qty is None) != (self.package_unit is None):
            raise ValueError('Provide package quantity and unit together')
        return self


class SectionView(BaseModel):
    id: UUID | None
    code: str
    label: str | None
    sort_order: int


class ProductLocationView(BaseModel):
    ingredient_id: UUID
    revision: int
    section_id: UUID | None
    package_qty: str | None
    package_unit: str | None


class StoreView(BaseModel):
    id: UUID
    revision: int
    name: str
    sections: list[SectionView]
    products: list[ProductLocationView]


class RecalculateBody(StrictBody):
    expected_revision: int = Field(ge=1, strict=True)
    expected_list_revision: int = Field(ge=0, strict=True)
    store_id: UUID | None = None


class ManualItemBody(StrictBody):
    label: Name
    quantity: PositiveMass
    unit: Unit
    category: Category = 'miscellaneous'


class ManualItemCreate(ManualItemBody):
    # Lets a client retry after a lost response without adding the item twice.
    client_operation_id: UUID | None = None


class ManualItemPatch(ManualItemBody):
    expected_revision: int = Field(ge=1, strict=True)


class ShoppingConflict(BaseModel):
    code: str
    production_id: UUID | None = None
    source_id: str | None = None
    lot_id: UUID | None = None
    raw_line: str | None = None
    params: dict[str, str] = Field(default_factory=dict)


class ShoppingItemView(BaseModel):
    id: UUID
    revision: int
    ingredient_id: UUID | None
    label: str
    state: str
    unit: str
    category: str
    gross_qty: str
    stock_qty: str
    required_qty: str
    purchase_qty: str
    purchased_qty: str
    outstanding_qty: str
    leftover_qty: str
    packages: int | None
    checked: bool
    # The user who recorded the purchase. Absent for stock and purchases from before this was stored.
    purchased_by: UUID | None = None
    manual: bool
    production_ids: list[UUID]
    recipe_ids: list[UUID]


class ShoppingSection(BaseModel):
    id: UUID | None
    code: str
    label: str | None
    items: list[ShoppingItemView]


class ComponentProductionView(BaseModel):
    batch_key: str
    component_version_id: UUID
    name: str
    required_qty: str
    stock_qty: str
    residual_qty: str
    unit: str
    production_ids: list[UUID]


class ShoppingView(BaseModel):
    list_id: UUID | None
    revision: int
    plan_id: UUID
    plan_revision: int
    store_id: UUID | None
    stale: bool
    scope: str = 'shared_confirmed_production'
    sections: list[ShoppingSection]
    conflicts: list[ShoppingConflict]
    components: list[ComponentProductionView]


class CheckItemBody(StrictBody):
    client_operation_id: UUID
    expected_revision: int = Field(ge=1, strict=True)
    checked: bool = Field(strict=True)

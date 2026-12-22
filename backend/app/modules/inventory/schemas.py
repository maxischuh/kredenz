from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, model_validator

from app.modules.nutrition.schemas import Mass, MetricCoverage, MetricName, Nutrient, PositiveMass, State, StrictBody


def trimmed(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError('Provide nonblank text')
    return value


Unit = Annotated[str, Field(min_length=1, max_length=20), AfterValidator(trimmed)]
Name = Annotated[str, Field(min_length=1, max_length=300), AfterValidator(trimmed)]


def retention_factor(value: str) -> str:
    from decimal import Decimal
    if Decimal(value) > 10:
        raise ValueError('Use a reviewed retention factor from 0 to 10')
    return value


Retention = Annotated[Nutrient, AfterValidator(retention_factor)]
Category = Literal['produce', 'bakery', 'dry_goods', 'canned_goods', 'refrigerated', 'meat_fish', 'miscellaneous', 'frozen']


class IngredientCreate(StrictBody):
    name: Name
    state: State
    default_unit: Unit = 'g'
    category: Category = 'miscellaneous'


class LocalTimeBody(StrictBody):
    local_time: str = Field(pattern=r'^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,6})?)?$')


class LocalTimeView(BaseModel):
    timezone: str
    choices: list[str]


class IngredientPatch(StrictBody):
    expected_revision: int = Field(ge=1, strict=True)
    category: Category
    default_unit: Unit


class ConversionBody(StrictBody):
    expected_revision: int = Field(ge=0, strict=True)
    source_qty: PositiveMass
    source_unit: Unit
    target_qty: PositiveMass
    target_unit: Unit
    confirmed: bool


class ConversionView(BaseModel):
    revision: int
    source_qty: str
    source_unit: str
    target_qty: str
    target_unit: str
    confirmed: bool


class PerishabilityBody(StrictBody):
    """A reviewed fact: perishable with a use-within period after purchase, or explicitly not perishable."""
    expected_revision: int = Field(ge=0, strict=True)
    perishable: bool = Field(strict=True)
    shelf_life_days: int | None = Field(default=None, ge=1, le=3650, strict=True)
    rule_source: Annotated[str, Field(min_length=1, max_length=2000, pattern=r'\S')]

    @model_validator(mode='after')
    def consistent(self):
        if self.perishable != (self.shelf_life_days is not None):
            raise ValueError('Only a perishable ingredient has a shelf life')
        return self


class PerishabilityView(BaseModel):
    revision: int
    perishable: bool
    shelf_life_days: int | None
    rule_source: str


class ComponentInputBody(StrictBody):
    ingredient_id: UUID | None = None
    raw_line: str = Field(max_length=1000)
    purchase_qty: Mass | None = None
    edible_qty: Mass | None = None
    profile_id: UUID | None = None
    edible_g: Mass | None = None
    unit: Unit | None = None
    confirmed: bool = False

    @model_validator(mode='after')
    def confirmation(self):
        if self.profile_id is not None and self.ingredient_id is None:
            raise ValueError('Pin a nutrient profile only to an identified ingredient')
        if (self.purchase_qty is None) != (self.unit is None):
            raise ValueError('Provide purchase quantity and unit together')
        if self.confirmed and (self.ingredient_id is None or self.purchase_qty is None):
            raise ValueError('Confirm ingredient identity and purchase quantity')
        return self


class ComponentCreate(StrictBody):
    component_id: UUID | None = None
    name: Name
    output_quantity: PositiveMass
    unit: Unit
    preparation_variant: Annotated[str, Field(max_length=200), AfterValidator(trimmed)]
    allergens: list[Name] = Field(default_factory=list, max_length=50)
    reuse_confirmed: bool = False
    storage_notes: str = Field(default='', max_length=3000)
    nutrient_retention: dict[MetricName, Retention] = Field(default_factory=dict)
    inputs: list[ComponentInputBody] = Field(min_length=1, max_length=200)


class ComponentInputView(BaseModel):
    id: UUID
    ingredient_id: UUID | None
    ingredient_name: str | None
    state: str | None
    raw_line: str
    purchase_qty: str | None
    edible_qty: str | None
    profile_id: UUID | None
    edible_g: str | None
    unit: str | None
    confirmed: bool


class ComponentNutritionView(BaseModel):
    """Absolute nutrients for one complete nominal batch, with per-output-unit values and coverage."""
    basis: Literal['batch'] = 'batch'
    source_version: str
    status: Literal['unknown', 'partial', 'complete']
    per_batch: dict[MetricName, str | None]
    per_unit: dict[MetricName, str | None]
    known_per_batch: dict[MetricName, str]
    coverage: dict[MetricName, MetricCoverage]
    retention_reviewed: dict[MetricName, bool]


class ComponentView(BaseModel):
    id: UUID
    revision: int
    component_id: UUID
    name: str
    output_quantity: str
    unit: str
    preparation_variant: str
    allergens: list[str]
    reuse_confirmed: bool
    storage_notes: str
    nutrient_retention: dict[MetricName, str]
    nutrition: ComponentNutritionView
    inputs: list[ComponentInputView]


class PurchaseMapping(StrictBody):
    expected_revision: int = Field(ge=1, strict=True)
    ingredient_id: UUID | None = None
    component_version_id: UUID | None = None
    quantity: Mass | None = None
    unit: Unit | None = None
    confirmed: bool = False

    @model_validator(mode='after')
    def selection(self):
        if self.ingredient_id and self.component_version_id:
            raise ValueError('Choose an ingredient or component')
        if (self.quantity is None) != (self.unit is None):
            raise ValueError('Provide quantity and unit together')
        if self.confirmed and (not (self.ingredient_id or self.component_version_id) or self.quantity is None):
            raise ValueError('Confirm the purchase identity and quantity')
        if self.component_version_id and (self.quantity is None or self.quantity == '0'):
            raise ValueError('A component use requires positive output')
        return self


class PurchaseLineView(BaseModel):
    id: UUID
    revision: int
    raw_line: str
    ingredient_id: UUID | None
    ingredient_name: str | None
    state: str | None
    component_version_id: UUID | None
    component_name: str | None
    quantity: str | None
    unit: str | None
    confirmed: bool


class RecipePurchaseView(BaseModel):
    recipe_id: UUID
    recipe_version_id: UUID
    revision: int
    servings: str | None
    lines: list[PurchaseLineView]


class LotBody(StrictBody):
    ingredient_id: UUID | None = None
    component_version_id: UUID | None = None
    shopping_item_id: UUID | None = None
    quantity: Mass
    unit: Unit
    status: Literal['available', 'consumed', 'discarded', 'quarantined'] = 'available'
    location: str = Field(default='', max_length=300)
    provenance: dict[str, str] = Field(default_factory=dict, max_length=30)
    available_at: datetime
    prepared_at: datetime | None = None
    opened_at: datetime | None = None
    cooled_at: datetime | None = None
    frozen_at: datetime | None = None
    thawed_at: datetime | None = None
    use_by: datetime | None = None
    best_before: datetime | None = None
    deadline_policy: Literal['unknown', 'exclusive', 'not_required'] = 'unknown'
    rule_source: str = Field(default='', max_length=1000)
    storage_confirmed: bool = False

    @model_validator(mode='after')
    def valid_lot(self):
        if bool(self.ingredient_id) == bool(self.component_version_id):
            raise ValueError('Choose exactly one stock identity')
        if (self.deadline_policy == 'exclusive') != (self.use_by is not None):
            raise ValueError('An exclusive deadline requires use_by; other policies must omit it')
        for field in ('available_at', 'prepared_at', 'opened_at', 'cooled_at', 'frozen_at', 'thawed_at', 'use_by', 'best_before'):
            value = getattr(self, field)
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError('Timestamps require an offset')
        if self.storage_confirmed and not self.rule_source.strip():
            raise ValueError('Record the storage/deadline confirmation source')
        if self.thawed_at and (not self.frozen_at or self.thawed_at < self.frozen_at):
            raise ValueError('Thawing must follow recorded freezing')
        if self.cooled_at and (not self.prepared_at or self.cooled_at < self.prepared_at):
            raise ValueError('Cooling must follow recorded preparation')
        return self


class LotPatch(LotBody):
    expected_revision: int = Field(ge=1, strict=True)


class ReserveBody(StrictBody):
    expected_revision: int = Field(ge=1, strict=True)
    production_id: UUID
    quantity: PositiveMass


class ReservationView(BaseModel):
    id: UUID
    revision: int
    production_id: UUID
    production_title: str
    quantity: str
    manual: bool


class LotView(LotBody):
    id: UUID
    revision: int
    label: str
    reserved_qty: str
    reservation_unit: str
    reservations: list[ReservationView]


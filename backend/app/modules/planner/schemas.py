from datetime import date
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator
from app.modules.nutrition.schemas import StrictBody
from app.modules.plans.schemas import DinerView
from .scoring import Mode

Metric = Literal['preference', 'nutrition', 'time', 'reuse', 'variety', 'waste']


class VariantRequest(StrictBody):
    expected_revision: int = Field(ge=1, strict=True)
    modes: list[Mode] = Field(default_factory=lambda: ['balanced', 'diverse', 'efficient'], min_length=1, max_length=4)
    node_limit: int = Field(default=2000, ge=1, le=10000, strict=True)
    weights: dict[Metric, Annotated[int, Field(ge=0, le=1000, strict=True)]] = Field(default_factory=dict)

    @model_validator(mode='after')
    def distinct_modes(self):
        if len(set(self.modes)) != len(self.modes):
            raise ValueError('Planning modes must be distinct')
        return self


class VariantConflict(BaseModel):
    code: str
    slot_id: UUID | None = None
    production_id: UUID | None = None
    params: dict[str, str | int] = Field(default_factory=dict)


class VariantMeal(BaseModel):
    meal_id: UUID
    local_date: date
    slot: str
    source_production_id: UUID
    production_id: UUID | None
    production_key: str | None
    recipe_version_id: UUID | None
    title: str
    locked: bool
    diners: list[DinerView]

    @model_validator(mode='after')
    def one_production(self):
        if (self.production_id is None) == (self.production_key is None):
            raise ValueError('A preview retains an existing production or names a new one')
        return self


class PurchaseDelta(BaseModel):
    ingredient_id: UUID
    label: str
    unit: str
    before: str
    after: str
    delta: str


class VariantView(BaseModel):
    id: UUID
    mode: Mode
    validation_status: Literal['unchecked'] = 'unchecked'
    can_approve: Literal[False] = False
    score: str | None
    metrics: dict[Metric, str | None]
    included_metrics: list[Metric]
    omitted_metrics: list[Metric]
    metric_reasons: dict[Metric, str]
    meals: list[VariantMeal]
    purchase_deltas: list[PurchaseDelta] | None
    conflicts: list[VariantConflict]


class VariantResult(BaseModel):
    plan_id: UUID
    plan_revision: int
    input_digest: str
    search_complete: bool
    visited_nodes: int
    assignments_count: int
    alternatives: list[VariantView]
    conflicts: list[VariantConflict]


class ApplyVariant(StrictBody):
    expected_revision: int = Field(ge=1, strict=True)

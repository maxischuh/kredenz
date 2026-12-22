"""Explicit actual facts; zero yield is a valid failed physical batch."""
from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator
from app.modules.nutrition.schemas import StrictBody, Mass, PositiveMass, ActualBatchNutritionView
from app.modules.inventory.schemas import Unit
from .safety import History
from .placement_schemas import StorageFact


class FoodHistory(StrictBody):
    available_at: datetime
    prepared_at: datetime
    opened_at: datetime | None = None
    cooled_at: datetime | None = None
    frozen_at: datetime | None = None
    thawed_at: datetime | None = None
    use_by: datetime | None = None
    deadline_policy: Literal['unknown','exclusive','not_required'] = 'unknown'
    rule_source: str = Field(default='',max_length=1000)
    storage_confirmed: bool = Field(default=False,strict=True)
    freezing_suitable: bool | None = Field(default=None,strict=True)
    thawing_confirmed: bool = Field(default=False,strict=True)
    location: str = Field(default='',max_length=300)

    def as_history(self,id):
        return History(id,**self.model_dump(exclude={'location'}))

    @model_validator(mode='after')
    def history(self):
        self.as_history('output')
        return self


class ActualInput(StrictBody):
    lot_id: UUID
    expected_revision: int = Field(ge=1,strict=True)
    quantity: PositiveMass


class BatchBody(StrictBody):
    client_operation_id: UUID
    production_id: UUID | None = None
    component_version_id: UUID | None = None
    expected_revision: int = Field(ge=1,strict=True)
    prepared_at: datetime
    completed_at: datetime
    actual_quantity: Mass
    unit: Unit
    inputs: list[ActualInput] = Field(max_length=200)
    # Explicitly states that nothing is deducted and input facts stay unknown.
    inputs_unrecorded: bool = Field(default=False,strict=True)
    output: FoodHistory
    status: Literal['available','quarantined'] = 'available'
    storage: StorageFact | None = None

    @model_validator(mode='after')
    def actual(self):
        if bool(self.production_id) == bool(self.component_version_id):
            raise ValueError('Choose exactly one actual output identity')
        if self.inputs_unrecorded == bool(self.inputs):
            raise ValueError('Record the inputs actually used or explicitly state that they are unrecorded')
        if self.inputs_unrecorded and self.component_version_id:
            raise ValueError('A prepared component lot requires its recorded inputs')
        for at in (self.prepared_at,self.completed_at):
            if at.tzinfo is None or at.utcoffset() is None:
                raise ValueError('Actual instants require an offset')
        if self.prepared_at > self.completed_at or self.output.prepared_at != self.prepared_at or self.output.available_at < self.completed_at:
            raise ValueError('Output history must preserve the actual batch instants')
        if len({row.lot_id for row in self.inputs}) != len(self.inputs):
            raise ValueError('Each physical input lot may occur only once')
        return self


class BatchView(BaseModel):
    id: UUID
    production_id: UUID | None
    component_version_id: UUID | None
    actual_quantity: str
    unit: str
    food_id: UUID | None
    lot_id: UUID | None


class FinishedView(BaseModel):
    id: UUID
    revision: int
    production_id: UUID
    batch_id: UUID
    quantity: str
    status: str
    history: FoodHistory


class ConsumptionBody(StrictBody):
    client_operation_id: UUID
    food_id: UUID
    expected_revision: int = Field(ge=1,strict=True)
    expected_outcome_revision: int = Field(ge=0,strict=True)
    quantity: PositiveMass
    at: datetime
    close_meal: bool = Field(default=True,strict=True)

    @model_validator(mode='after')
    def instant(self):
        if self.at.tzinfo is None or self.at.utcoffset() is None:
            raise ValueError('Actual consumption requires an offset')
        return self


class OutcomeBody(StrictBody):
    client_operation_id: UUID
    expected_revision: int = Field(ge=0,strict=True)
    closed: bool = Field(strict=True)


class OutcomeView(BaseModel):
    event_id: UUID
    revision: int
    closed: bool
    consumed_quantity: str


class PlannedInput(BaseModel):
    lot_id: UUID
    quantity: str
    unit: str


class MissingInput(BaseModel):
    source_id: UUID
    raw_line: str
    code: Literal['UNRESOLVED','NOT_IN_STOCK']
    quantity: str | None
    unit: str | None
    lot_conflicts: list[str]


class CookingInputsView(BaseModel):
    """A suggestion for an actual cooking record. Reading it spends or reserves nothing."""
    production_id: UUID
    servings: str
    inputs: list[PlannedInput]
    missing: list[MissingInput]


class BatchRecordView(BaseModel):
    id: UUID
    output_food_id: UUID | None
    output_lot_id: UUID | None
    production_id: UUID | None
    component_version_id: UUID | None
    actual_quantity: str
    unit: str
    prepared_at: datetime
    completed_at: datetime
    input_snapshot: list[dict]
    nutrition: ActualBatchNutritionView


class FoodUpdate(StrictBody):
    client_operation_id: UUID
    expected_revision: int = Field(ge=1,strict=True)
    action: Literal['storage','quarantine','release','discard']
    quantity: PositiveMass | None = None
    reason: str = Field(min_length=1,max_length=1000)
    history: FoodHistory | None = None

    @model_validator(mode='after')
    def explanation(self):
        if self.quantity is not None and self.action != 'discard':
            raise ValueError('An actual disposal quantity belongs only to a discard action')
        if not self.reason.strip():
            raise ValueError('Explain the actual storage or disposal change')
        return self


class FoodChangeView(BaseModel):
    id: UUID
    food_id: UUID
    at: datetime
    action: str
    reason: str
    before: FinishedView
    after: FinishedView

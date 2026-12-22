"""Explicit occupied space, independently of food-condition/history review."""
from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel,Field,model_validator
from app.modules.nutrition.schemas import StrictBody,PositiveMass
from app.modules.inventory.schemas import Unit


class StorageFact(StrictBody):
    storage_id: UUID | None = None
    space_quantity: PositiveMass | None = None
    unit: Unit | None = None
    state: Literal['ambient','chilled','frozen'] | None = None
    since: datetime
    quantity_mode: Literal['fixed','linear_remaining'] = 'fixed'
    not_required_confirmed: bool = Field(default=False,strict=True)
    reviewed: bool = Field(default=False,strict=True)
    rule_source: str = Field(default='',max_length=1000)

    @model_validator(mode='after')
    def facts(self):
        if self.since.tzinfo is None or self.since.utcoffset() is None:
            raise ValueError('Actual location changes need an offset')
        fields = (self.storage_id,self.space_quantity,self.unit,self.state)
        if any(value is not None for value in fields) and not all(value is not None for value in fields):
            raise ValueError('Specify location, occupied quantity, unit and thermal state together')
        if self.not_required_confirmed and self.storage_id:
            raise ValueError('A reviewed exemption cannot also occupy a location')
        if self.reviewed and (not self.rule_source.strip() or not (self.storage_id or self.not_required_confirmed)):
            raise ValueError('Review a location or explicit exemption with its source')
        return self


class PlacementUpdate(StorageFact):
    client_operation_id: UUID
    expected_revision: int = Field(ge=0,strict=True)


class PlacementView(BaseModel):
    id: UUID
    revision: int
    batch_id: UUID
    food_id: UUID | None
    lot_id: UUID | None
    storage_id: UUID | None
    space_quantity: str | None
    unit: str | None
    state: str | None
    since: datetime
    quantity_mode: str
    not_required_confirmed: bool
    reviewed: bool
    rule_source: str
    reviewed_quantity: str
    remaining_quantity: str
    output_unit: str
    status: str


class PlacementChangeView(BaseModel):
    id: UUID
    at: datetime
    before: PlacementView | None
    after: PlacementView

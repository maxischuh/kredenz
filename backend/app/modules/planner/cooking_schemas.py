"""Explicit reviewed kitchen facts; absent data never becomes a default appliance."""
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, model_validator
from app.modules.nutrition.schemas import StrictBody
from app.modules.plans.schemas import Quantity

Name = Annotated[str, Field(min_length=1, max_length=200, pattern=r'\S')]
Key = Annotated[str, Field(min_length=1, max_length=100, pattern=r'^[A-Za-z0-9_-]+$')]


class TimeWindow(StrictBody):
    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode='after')
    def ordered(self):
        if self.start >= self.end:
            raise ValueError('A nonempty half-open interval is required')
        return self


class ResourceBody(StrictBody):
    name: Name
    capacity: int = Field(ge=1, le=10000, strict=True)
    windows: list[TimeWindow] | None = Field(default=None, max_length=1000)


class ResourceUpdate(ResourceBody):
    expected_revision: int = Field(ge=1, strict=True)


class ResourceView(ResourceBody):
    id: UUID
    revision: int


class CookBody(StrictBody):
    membership_id: UUID | None = None
    guest_key: str | None = Field(default=None, min_length=1, max_length=100)
    name: Name
    windows: list[TimeWindow] = Field(max_length=1000)

    @model_validator(mode='after')
    def identity(self):
        if (self.membership_id is None) == (self.guest_key is None):
            raise ValueError('Choose a member or an accountless cook')
        if self.guest_key is not None and not self.guest_key.strip():
            raise ValueError('A guest key cannot be blank')
        windows = sorted(self.windows, key=lambda row: row.start)
        if any(a.end > b.start for a, b in zip(windows, windows[1:])):
            raise ValueError('Cook windows cannot overlap')
        return self


class CookUpdate(CookBody):
    expected_revision: int = Field(ge=1, strict=True)


class CookView(CookBody):
    id: UUID
    revision: int


class StepUse(StrictBody):
    resource_id: UUID
    units: int = Field(ge=1, le=10000, strict=True)


class WorkflowStep(StrictBody):
    key: Key
    label: Name
    kind: Literal['active', 'passive', 'storage']
    duration_minutes: int = Field(ge=1, le=10080, strict=True)
    predecessors: list[Key] = Field(default_factory=list, max_length=200)
    resources: list[StepUse] = Field(default_factory=list, max_length=100)
    active_cooks: int = Field(ge=0, le=100, strict=True)
    output: str | None = Field(default=None, max_length=1000)

    @model_validator(mode='after')
    def distinct(self):
        if len(set(self.predecessors)) != len(self.predecessors) or len({row.resource_id for row in self.resources}) != len(self.resources):
            raise ValueError('Dependencies and resource requirements must be unique')
        if self.kind == 'active' and not self.active_cooks:
            raise ValueError('An active step requires at least one cook')
        return self


class WorkflowBody(StrictBody):
    expected_revision: int = Field(ge=0, strict=True)
    batch_servings: Quantity
    reviewed: bool = Field(strict=True)
    rule_source: str = Field(max_length=2000)
    cuisines: list[Name] = Field(default_factory=list, max_length=20)
    allergens: list[UUID] = Field(default_factory=list, max_length=100)
    allergens_reviewed: bool = Field(strict=True)
    # Batch duration/resources are explicitly reviewed for batch_servings;
    # partial batches conservatively retain the full reviewed workflow.
    steps: list[WorkflowStep] = Field(min_length=1, max_length=200)

    @model_validator(mode='after')
    def workflow(self):
        keys = {row.key for row in self.steps}
        if len(keys) != len(self.steps):
            raise ValueError('Workflow step keys must be distinct')
        if any(previous not in keys for row in self.steps for previous in row.predecessors):
            raise ValueError('A dependency must name a step of this workflow')
        if len(set(self.cuisines)) != len(self.cuisines) or len(set(self.allergens)) != len(self.allergens):
            raise ValueError('Reviewed labels must be distinct')
        if self.reviewed and not self.rule_source.strip():
            raise ValueError('A reviewed workflow requires provenance')
        return self


class ComponentWorkflowBody(StrictBody):
    """Reviewed preparation of one immutable component version for its full defined output."""
    expected_revision: int = Field(ge=0, strict=True)
    reviewed: bool = Field(strict=True)
    rule_source: str = Field(max_length=2000)
    prepared_step: Key
    deadline_policy: Literal['exclusive', 'not_required']
    use_by_minutes: int | None = Field(default=None, ge=1, le=525600, strict=True)
    storage_not_required_confirmed: bool = Field(strict=True)
    steps: list[WorkflowStep] = Field(min_length=1, max_length=200)

    @model_validator(mode='after')
    def workflow(self):
        keys = {row.key for row in self.steps}
        if len(keys) != len(self.steps):
            raise ValueError('Workflow step keys must be distinct')
        if any(previous not in keys for row in self.steps for previous in row.predecessors):
            raise ValueError('A dependency must name a step of this workflow')
        if self.prepared_step not in keys:
            raise ValueError('The prepared step must name a step of this workflow')
        if (self.deadline_policy == 'exclusive') != (self.use_by_minutes is not None):
            raise ValueError('Only an exclusive deadline specifies use_by_minutes')
        if self.reviewed and not self.rule_source.strip():
            raise ValueError('A reviewed workflow requires provenance')
        return self


class ComponentWorkflowView(ComponentWorkflowBody):
    needs_review: bool
    component_version_id: UUID
    revision: int
    output_quantity: str
    unit: str


class WorkflowView(WorkflowBody):
    needs_review: bool
    recipe_version_id: UUID
    revision: int


class KitchenView(BaseModel):
    resources: list[ResourceView]
    cooks: list[CookView]
    storages: list['StorageView'] = Field(default_factory=list)
    allergens: list['AllergenView'] = Field(default_factory=list)


class ProductionWindow(StrictBody):
    production_id: UUID
    window: TimeWindow
    step_windows: dict[Key, TimeWindow] = Field(default_factory=dict,max_length=200)


class MealTime(StrictBody):
    meal_id: UUID
    at: AwareDatetime


class TimingBody(StrictBody):
    expected_revision: int = Field(ge=0, strict=True)
    expected_plan_revision: int = Field(ge=1, strict=True)
    productions: list[ProductionWindow] = Field(max_length=1000)
    meals: list[MealTime] = Field(max_length=1000)
    handling: list['ProductionHandling'] = Field(default_factory=list, max_length=1000)
    search_limit: int = Field(default=10000, ge=1, le=100000, strict=True)
    solver: Literal['reference', 'cp_sat'] = 'reference'
    solver_time_limit_seconds: int = Field(default=5, ge=1, le=60, strict=True)

    @model_validator(mode='after')
    def distinct(self):
        if len({row.production_id for row in self.handling}) != len(self.handling):
            raise ValueError('Production handling may occur once per identity')
        if len({row.production_id for row in self.productions}) != len(self.productions) or len({row.meal_id for row in self.meals}) != len(self.meals):
            raise ValueError('A production window and consumption instant can occur once per identity')
        return self


class TimingView(BaseModel):
    revision: int
    plan_revision: int
    productions: list[ProductionWindow]
    meals: list[MealTime]
    handling: list['ProductionHandling']
    search_limit: int
    solver: Literal['reference', 'cp_sat']
    solver_time_limit_seconds: int


class CookingConflict(BaseModel):
    code: str
    subject_id: str = ''
    resource_id: str = ''
    reason: str


class ScheduledStep(BaseModel):
    id: str
    production_id: UUID | None
    component_version_id: UUID | None = None
    label: str
    kind: Literal['active', 'passive', 'storage']
    start: datetime
    end: datetime
    cook_ids: list[UUID]
    resources: list[StepUse]
    output: str | None


class ScheduleView(BaseModel):
    plan_id: UUID
    plan_revision: int
    timing_revision: int
    input_digest: str
    search_complete: bool
    attempts: int
    elapsed_minutes: int | None
    person_minutes: int | None
    steps: list[ScheduledStep]
    conflicts: list[CookingConflict]
    can_approve: bool
    storage_allocations: list['StorageAllocationView'] = Field(default_factory=list)
    actual_storage_allocations: list['ActualStorageAllocationView'] = Field(default_factory=list)
    solver_status: str
    solver_time_limit_seconds: int | None
    schedule_digest: str | None = None
    release_id: UUID | None = None
    matches_release: bool | None = None


StorageState = Literal['ambient','chilled','frozen']


class StorageBody(StrictBody):
    states: list[StorageState] = Field(default_factory=list, max_length=3)
    capabilities_confirmed: bool = Field(default=False,strict=True)
    capabilities_rule_source: str = Field(default='', max_length=2000)
    name: Name
    capacity: Quantity | None = None
    unit: Annotated[str, Field(min_length=1, max_length=20)]
    confirmed: bool = Field(strict=True)


    @model_validator(mode='after')
    def reviewed_capabilities(self):
        if len(set(self.states)) != len(self.states):
            raise ValueError('Storage states must be distinct')
        if self.capabilities_confirmed and (not self.states or not self.capabilities_rule_source.strip()):
            raise ValueError('Confirmed storage capabilities require states and provenance')
        return self


class StorageUpdate(StorageBody):
    expected_revision: int = Field(ge=1, strict=True)


class StorageView(StorageBody):
    id: UUID
    revision: int


class RequirementBody(StrictBody):
    expected_revision: int = Field(ge=0, strict=True)
    membership_id: UUID | None = None
    guest_key: str | None = Field(default=None, min_length=1, max_length=100)
    excluded_allergens: list[UUID] = Field(max_length=100)
    reviewed: bool = Field(strict=True)

    @model_validator(mode='after')
    def identity(self):
        if (self.membership_id is None) == (self.guest_key is None):
            raise ValueError('Choose a member or an accountless diner')
        if self.guest_key is not None and not self.guest_key.strip():
            raise ValueError('A guest key cannot be blank')
        if len(set(self.excluded_allergens)) != len(self.excluded_allergens):
            raise ValueError('Allergen identities must be distinct')
        return self


class RequirementView(RequirementBody):
    revision: int


class StorageAction(StrictBody):
    quantity_mode: Literal['fixed','linear_remaining'] = 'fixed'
    storage_id: UUID
    quantity: Quantity
    unit: Annotated[str, Field(min_length=1,max_length=20)]
    state: StorageState
    start_step: Key
    start_boundary: Literal['start','end'] = 'end'
    end_step: Key | None = None
    end_boundary: Literal['start','end'] = 'end'


class ProductionHandling(StrictBody):
    meal_ready_steps: dict[UUID, Key] = Field(default_factory=dict,max_length=1000)
    storage_actions: list[StorageAction] = Field(default_factory=list,max_length=100)
    cooling_latest_at: AwareDatetime | None = None
    cooling_not_required_confirmed: bool = Field(default=False,strict=True)
    production_id: UUID
    deadline_policy: Literal['unknown','exclusive','not_required']
    use_by: AwareDatetime | None = None
    storage_confirmed: bool = Field(strict=True)
    rule_source: str = Field(max_length=2000)
    # Keys name explicit workflow milestones. A key applies to every batch;
    # histories use the earliest preparation and latest completion conservatively.
    prepared_step: Key
    cooled_step: Key | None = None
    frozen_step: Key | None = None
    thawed_step: Key | None = None
    freezing_suitable: bool | None = Field(default=None,strict=True)
    thawing_confirmed: bool = Field(default=False,strict=True)
    storage_id: UUID | None = None
    storage_state: StorageState | None = None
    storage_quantity: Quantity | None = None
    storage_unit: str | None = Field(default=None, min_length=1, max_length=20)
    storage_not_required_confirmed: bool = Field(default=False,strict=True)

    @model_validator(mode='after')
    def explicit_policy(self):
        if (self.deadline_policy == 'exclusive') != (self.use_by is not None):
            raise ValueError('Only an exclusive deadline specifies use_by')
        if any(value is not None for value in (self.storage_id,self.storage_quantity,self.storage_unit)) and not all(value is not None for value in (self.storage_id,self.storage_quantity,self.storage_unit)):
            raise ValueError('Storage requires an identity, quantity and unit')
        if self.storage_state is not None and self.storage_id is None:
            raise ValueError('A storage state requires a location')
        if self.storage_actions and (self.storage_id is not None or self.storage_not_required_confirmed):
            raise ValueError('Choose phased storage, one location or explicit no-storage declaration')
        if self.storage_not_required_confirmed and self.storage_id is not None:
            raise ValueError('Choose a storage location or explicit no-storage declaration')
        return self


class ReleaseBody(StrictBody):
    expected_revision: int = Field(ge=1, strict=True)
    input_digest: Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]
    schedule_digest: Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')] | None = None


class ReleaseView(BaseModel):
    id: UUID
    plan_id: UUID
    input_digest: str
    current: bool
    sequence: int
    schedule_digest: str


class AllergenBody(StrictBody):
    name: Name


class AllergenView(AllergenBody):
    id: UUID
    revision: int



class StorageAllocationView(BaseModel):
    production_id: UUID
    batch_number: int
    storage_id: UUID
    state: StorageState | None
    start: datetime
    end: datetime
    quantity: str
    quantity_approximate: bool
    unit: str


class ActualStorageAllocationView(BaseModel):
    output_id: UUID
    storage_id: UUID
    state: StorageState | None
    start: datetime
    end: datetime
    quantity: str
    quantity_approximate: bool
    unit: str

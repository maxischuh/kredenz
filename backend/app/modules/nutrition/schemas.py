from datetime import datetime
from decimal import Decimal
from typing import Annotated,Literal
from uuid import UUID
import re
from pydantic import AfterValidator,BaseModel,ConfigDict,Field,model_validator,field_validator

ManualTag=Literal['high_carbohydrate','guilty_pleasure']
MetricName=Literal['kcal','protein_g','fibre_g','carbs_g','fat_g']
State=Literal['raw','cooked','dry','drained','as_sold','frozen','unknown']


def decimal_value(value:str,places=8,positive=False):
    if not re.fullmatch(r'\d+(?:\.\d+)?',value):raise ValueError('Use a decimal string with a point')
    number=Decimal(value)
    if not 0<=number<Decimal('10000000000') or (positive and number==0) or len(value.partition('.')[2].rstrip('0'))>places:
        raise ValueError('Quantity is outside the supported range or precision')
    integer,_,fraction=value.partition('.')
    return (integer.lstrip('0') or '0')+('.'+fraction.rstrip('0') if fraction.rstrip('0') else '')

Nutrient=Annotated[str,AfterValidator(decimal_value)]
Mass=Annotated[str,AfterValidator(lambda value:decimal_value(value,4))]
PositiveMass=Annotated[str,AfterValidator(lambda value:decimal_value(value,4,True))]


class StrictBody(BaseModel):
    model_config=ConfigDict(extra='forbid')


class MetricCoverage(BaseModel):
    known_inputs:int
    total_inputs:int
    known_edible_g:str
    total_edible_g:str|None
    complete:bool


class NutrientSource(BaseModel):
    source:Literal['mela','calculated','unknown']
    source_version:str|None
    basis:str
    verified:bool


class ComponentNutritionReview(BaseModel):
    """Why an explicitly mapped component use leaves recipe nutrient metrics unknown."""
    source_line_id:UUID
    component_version_id:UUID
    unconfirmed:bool
    missing_metrics:list[MetricName]
    retention_unreviewed:list[MetricName]


class NutritionView(BaseModel):
    kcal:str|None=None
    protein_g:str|None=None
    fibre_g:str|None=None
    carbs_g:str|None=None
    fat_g:str|None=None
    protein_score:str|None=None
    fibre_score:str|None=None
    protein_score_display:str|None=None
    fibre_score_display:str|None=None
    protein_rounding_crosses_threshold:bool=False
    protein_band:Literal['very_high','high','good','moderate','low']|None=None
    fibre_band:Literal['high','good','moderate','low']|None=None
    protein_tags_enabled:bool=True
    fibre_tags_enabled:bool=True
    status:Literal['unknown','partial','complete','needs_review']='unknown'
    source:str='mela'
    source_version:str|None=None
    basis:str='serving'
    estimated:bool=False
    metric_sources:dict[MetricName,NutrientSource]=Field(default_factory=dict)
    coverage:dict[MetricName,MetricCoverage]=Field(default_factory=dict)
    component_reviews:list[ComponentNutritionReview]=Field(default_factory=list)


class ActualBatchNutritionView(BaseModel):
    """Recorded inputs over the recorded output; null where any relevant input or review is missing."""
    basis:Literal['actual_yield']='actual_yield'
    source_version:str
    status:Literal['unknown','partial','complete']
    output_quantity:str
    unit:str
    per_batch:dict[MetricName,str|None]
    per_unit:dict[MetricName,str|None]
    known_per_batch:dict[MetricName,str]
    coverage:dict[MetricName,MetricCoverage]
    retention_reviewed:dict[MetricName,bool]
    unrecorded_inputs:list[str]
    unplanned_inputs:list[str]


class ConsumptionCoverage(BaseModel):
    known_consumptions:int
    total_consumptions:int
    complete:bool


class ConsumptionEntryView(BaseModel):
    consumption_id:UUID
    batch_id:UUID
    food_id:UUID
    quantity:str
    at:datetime


class ActualConsumptionNutritionView(BaseModel):
    """Shared-meal nutrition of recorded consumption; never split among diners."""
    basis:Literal['actual_consumption']='actual_consumption'
    event_id:UUID
    source_version:str
    status:Literal['none','unknown','partial','complete']
    consumed_quantity:str
    totals:dict[MetricName,str|None]
    known_totals:dict[MetricName,str]
    coverage:dict[MetricName,ConsumptionCoverage]
    entries:list[ConsumptionEntryView]


class SourceDatasetView(BaseModel):
    id:UUID
    source:str
    version:str
    release:str
    digest:str
    attribution:str
    license_url:str
    source_url:str
    modifications:str


class FoodView(BaseModel):
    id:UUID
    source_key:str
    name_de:str
    name_en:str
    values:dict[MetricName,str|None]
    provenance:dict[str,dict[str,str|None]]
    dataset:SourceDatasetView


class FoodSearch(BaseModel):
    items:list[FoodView]
    next_cursor:str|None


class CustomProfile(StrictBody):
    name:str=Field(min_length=1,max_length=300)
    source:Literal['custom','label']='custom'
    source_label:str=Field(min_length=1,max_length=300)
    basis_g:PositiveMass='100'
    kcal:Nutrient|None=None
    protein_g:Nutrient|None=None
    fibre_g:Nutrient|None=None
    carbs_g:Nutrient|None=None
    fat_g:Nutrient|None=None

    @model_validator(mode='after')
    def nonblank(self):
        if not self.name.strip() or not self.source_label.strip():raise ValueError('Provide a source label and food name')
        return self


class MappingPatch(StrictBody):
    expected_revision:int=Field(ge=1,strict=True)
    ingredient_id:UUID|None=None
    food_entry_id:UUID|None=None
    custom_profile:CustomProfile|None=None
    state:State='unknown'
    edible_g:Mass|None=None
    purchase_qty:Mass|None=None
    purchase_unit:str|None=Field(default=None,min_length=1,max_length=20)
    confirmed:bool=False

    @model_validator(mode='after')
    def selection(self):
        count=sum(item is not None for item in (self.ingredient_id,self.food_entry_id,self.custom_profile))
        if count>1:raise ValueError('Choose exactly one profile source')
        if self.confirmed and (count!=1 or self.edible_g is None or self.state=='unknown'):
            raise ValueError('Confirm the source, edible mass and food state')
        if (self.purchase_qty is None)!=(self.purchase_unit is None):raise ValueError('Provide purchase quantity and unit together')
        if self.purchase_unit is not None:
            self.purchase_unit=self.purchase_unit.strip()
            if not self.purchase_unit:raise ValueError('Provide a nonblank purchase unit')
        return self


class SourcePreferencePatch(StrictBody):
    expected_revision:int=Field(ge=1,strict=True)
    source_choices:dict[MetricName,Literal['mela','calculated']]|None=None
    manual_tags:list[ManualTag]|None=Field(default=None,max_length=2)

    @model_validator(mode='after')
    def valid_changes(self):
        if self.source_choices is None and self.manual_tags is None:raise ValueError('Provide a source or manual tag change')
        if self.manual_tags and len(set(self.manual_tags))!=len(self.manual_tags):raise ValueError('Duplicate manual tags')
        return self


class IngredientView(BaseModel):
    id:UUID
    revision:int
    canonical_name:str
    state:str
    default_unit:str
    category:str
    profile_id:UUID|None
    source_label:str|None
    source_version:str|None
    source:str|None
    basis_g:str|None
    values:dict[MetricName,str|None]


class IngredientLineView(BaseModel):
    id:UUID
    revision:int
    position:int
    raw_line:str
    ingredient_id:UUID|None
    profile_id:UUID|None
    food_entry_id:UUID|None
    profile_source:str|None
    profile_basis_g:str|None
    profile_values:dict[MetricName,str|None]
    ingredient_name:str|None
    state:str
    edible_g:str|None
    purchase_qty:str|None
    purchase_unit:str|None
    confirmed:bool
    suggested_edible_g:str|None
    source_label:str|None
    source_version:str|None
    candidates:list[IngredientView]


class NutritionConflictView(BaseModel):
    code:str
    metric:MetricName|None=None
    params:dict[str,str|int]=Field(default_factory=dict)


class RecipeNutrition(BaseModel):
    recipe_id:UUID
    recipe_version_id:UUID
    revision:int
    servings:str|None
    effective:NutritionView
    mela:NutritionView
    calculated:NutritionView
    source_choices:dict[MetricName,Literal['mela','calculated']]
    manual_tags:list[str]
    conflicts:list[NutritionConflictView]
    ingredients:list[IngredientLineView]
    attribution:list[SourceDatasetView]


class TargetPatch(StrictBody):
    expected_revision:int=Field(ge=0,strict=True)
    kcal:PositiveMass|None=None
    protein_g:PositiveMass|None=None
    fibre_g:PositiveMass|None=None
    share_with_planner:bool|None=Field(default=None,strict=True)


class TargetView(BaseModel):
    revision:int
    kcal:str|None
    protein_g:str|None
    fibre_g:str|None
    share_with_planner:bool=False


class SettingsPatch(StrictBody):
    expected_revision:int=Field(ge=0,strict=True)
    protein_thresholds:list[PositiveMass]=Field(min_length=4,max_length=4)
    fibre_thresholds:list[PositiveMass]=Field(min_length=3,max_length=3)
    protein_tags:bool
    fibre_tags:bool

    @field_validator('protein_thresholds','fibre_thresholds')
    @classmethod
    def ascending(cls,values):
        numbers=[Decimal(value) for value in values]
        if any(left>=right for left,right in zip(numbers,numbers[1:])):raise ValueError('Thresholds must be strictly ascending')
        return values


class SettingsView(BaseModel):
    revision:int
    protein_thresholds:list[str]
    fibre_thresholds:list[str]
    protein_tags:bool
    fibre_tags:bool


class IntakeCoverage(BaseModel):
    known_meals:int
    total_meals:int
    complete:bool


class PersonalMealNutrition(BaseModel):
    meal_id:UUID
    title:str
    slot:str
    portions:str
    values:dict[MetricName,str|None]
    warnings:list[str]


class PersonalDayNutrition(BaseModel):
    local_date:str
    status:Literal['empty','partial','complete']
    meals:list[PersonalMealNutrition]
    totals:NutritionView
    known_totals:dict[MetricName,str|None]
    coverage:dict[MetricName,IntakeCoverage]
    target_progress:dict[MetricName,str|None]


class PersonalWeekNutrition(BaseModel):
    plan_id:UUID
    week_start:str
    status:Literal['empty','partial','complete']
    days:list[PersonalDayNutrition]
    totals:NutritionView
    known_totals:dict[MetricName,str|None]
    coverage:dict[MetricName,IntakeCoverage]
    planned_days:int
    complete_days:int
    targets:TargetView
    target_progress:dict[MetricName,str|None]
    scope:Literal['planned_intake']='planned_intake'

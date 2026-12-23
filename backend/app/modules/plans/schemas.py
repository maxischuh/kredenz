from datetime import date
from decimal import Decimal
import re
from typing import Annotated, Literal
from uuid import UUID
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator


def positive_quantity(value:str)->str:
    if not re.fullmatch(r'\d+(?:\.\d+)?',value):
        raise ValueError('Use a decimal string with a point')
    if not 0<Decimal(value)<Decimal('10000000000') or len(value.partition('.')[2].rstrip('0'))>4:
        raise ValueError('Use a positive NUMERIC(14,4) quantity')
    integer,_,fraction=value.partition('.')
    return (integer.lstrip('0') or '0')+('.'+fraction.rstrip('0') if fraction.rstrip('0') else '')


Quantity=Annotated[str,AfterValidator(positive_quantity)]


class StrictBody(BaseModel):
    model_config=ConfigDict(extra='forbid')


class DinerInput(StrictBody):
    membership_id:UUID|None=None
    guest_key:str|None=Field(default=None,min_length=1,max_length=100)
    portions:Quantity='1'

    @model_validator(mode='after')
    def one_identity(self):
        if (self.membership_id is None)==(self.guest_key is None):
            raise ValueError('Provide exactly one diner identity')
        if self.guest_key is not None and not self.guest_key.strip():
            raise ValueError('Guest identity cannot be blank')
        return self


class MealInput(StrictBody):
    id:UUID|None=None
    local_date:date
    slot:str=Field(min_length=1,max_length=80)
    production_key:str|None=Field(default=None,min_length=1,max_length=100)
    production_id:UUID|None=None
    recipe_version_id:UUID|None=None
    manual_title:str|None=Field(default=None,min_length=1,max_length=300)
    locked:bool=False
    diners:list[DinerInput]=Field(max_length=1000)

    @field_validator('local_date',mode='before')
    @classmethod
    def calendar_date(cls,value):
        if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):
            raise ValueError('Use a YYYY-MM-DD calendar date')
        return value

    @model_validator(mode='after')
    def identities(self):
        if (self.production_key is None)==(self.production_id is None):
            raise ValueError('Provide a production key or existing production ID')
        if (self.recipe_version_id is None)==(self.manual_title is None):
            raise ValueError('Choose a recipe version or a manual meal title')
        if not self.slot.strip() or (self.manual_title is not None and not self.manual_title.strip()):
            raise ValueError('Meal text cannot be blank')
        identities=[('member',str(diner.membership_id)) if diner.membership_id else ('guest',diner.guest_key) for diner in self.diners]
        if len(set(identities))!=len(identities):
            raise ValueError('A diner may occur once in each meal')
        return self


class PlanCreate(StrictBody):
    week_start:date
    meals:list[MealInput]=Field(max_length=1000)
    round_id:UUID|None=None

    @field_validator('week_start',mode='before')
    @classmethod
    def calendar_date(cls,value):
        if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):
            raise ValueError('Use a YYYY-MM-DD calendar date')
        return value

    @field_validator('week_start')
    @classmethod
    def monday(cls,value):
        if value.weekday()!=0:
            raise ValueError('Week start must be Monday')
        return value


class PlanPatch(StrictBody):
    expected_revision:int=Field(ge=1,strict=True)
    meals:list[MealInput]=Field(default_factory=list,max_length=1000)
    removed_meal_ids:list[UUID]=Field(default_factory=list,max_length=1000)
    locks:dict[UUID,bool]=Field(default_factory=dict)

    @model_validator(mode='after')
    def has_changes(self):
        if not (self.meals or self.removed_meal_ids or self.locks):
            raise ValueError('Provide at least one plan change')
        update_ids=[meal.id for meal in self.meals if meal.id]
        if len(update_ids)!=len(set(update_ids)) or len(self.removed_meal_ids)!=len(set(self.removed_meal_ids)) or set(update_ids)&set(self.removed_meal_ids):
            raise ValueError('Conflicting or duplicate meal changes')
        return self


class PlanConfirm(StrictBody):
    expected_revision:int=Field(ge=1,strict=True)


class DinerView(DinerInput):
    pass


class MealView(BaseModel):
    event_id:UUID
    id:UUID
    local_date:date
    slot:str
    production_id:UUID
    recipe_version_id:UUID|None
    manual_title:str|None
    title:str
    locked:bool
    diners:list[DinerView]


class ProductionView(BaseModel):
    production_id:UUID
    recipe_version_id:UUID|None
    manual_title:str|None
    servings:str
    base_servings:str|None
    scale_factor:str|None
    voter_ids:list[UUID]
    match_status:Literal['manual','pending','rejected','review','matched']
    existing_servings:str
    demand_delta:str


class PlanConflict(BaseModel):
    severity:Literal['error','warning']='error'
    code:str
    production_id:UUID|None=None
    params:dict[str,str|int]=Field(default_factory=dict)


class PlanSummary(BaseModel):
    id:UUID
    revision:int
    input_revision:int
    week_start:date
    state:Literal['draft','confirmed','superseded']
    based_on_plan_id:UUID|None
    round_id:UUID|None


class PlanView(PlanSummary):
    total_servings:str
    daily_servings:dict[str,str]
    meals:list[MealView]
    productions:list[ProductionView]
    conflicts:list[PlanConflict]
    demand_delta:dict[str,str]


class ProductionSummary(BaseModel):
    id:UUID
    revision:int
    recipe_version_id:UUID|None
    manual_title:str|None
    title:str
    yield_portions:str
    actual_portions:str|None
    first_consumption:date
    remaining_portions:str|None=None
    in_current_plan:bool=True


NeedType=Literal['main','side','breakfast','snack','dessert']
Count=Annotated[int,Field(ge=0,le=7,strict=True)]


def quantity_or_zero(value:str)->str:
    return '0' if re.fullmatch(r'0+(?:\.0+)?',value) else positive_quantity(value)


class NeedsBody(StrictBody):
    expected_revision:int=Field(ge=0,strict=True)
    lunch_portions:Annotated[str,AfterValidator(quantity_or_zero)]
    dinner_portions:Annotated[str,AfterValidator(quantity_or_zero)]
    mains:Count
    sides:Count
    breakfasts:Count
    snacks:Count
    desserts:Count


class SwipeRange(BaseModel):
    """Fewest and most cards for one person."""
    least:int
    most:int


class NeedsView(BaseModel):
    revision:int
    members:int
    lunch_portions:str
    dinner_portions:str
    mains:int
    sides:int
    breakfasts:int
    snacks:int
    desserts:int
    swipes:SwipeRange


class WeekGap(BaseModel):
    """Open days for mains, or missing dishes of another type."""
    dish_type:NeedType
    missing:int


class FilledPlan(BaseModel):
    plan:PlanView
    gaps:list[WeekGap]


class SharedPart(BaseModel):
    name:str
    titles:list[str]

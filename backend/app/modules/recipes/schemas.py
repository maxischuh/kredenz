from decimal import Decimal
from typing import Literal
from uuid import UUID
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator


from app.modules.nutrition.schemas import NutritionView,ManualTag


DishType = Literal['main','breakfast','snack','dessert','side','sauce','drink']
Cuisine = Literal['asian','indian','middle_eastern','mediterranean','italian','european','mexican','american']


class RecipeCard(BaseModel):
    id: UUID
    revision: int
    title: str
    servings: str | None
    total_min: int | None
    active_min: int | None = None
    thumbnail_url: str | None
    tags: list[str]
    manual_tags:list[ManualTag]=Field(default_factory=list)
    emojis: list[str] = ['🍲']
    dish_types: list[DishType]
    treat: bool
    type_origin: Literal['suggested','agent','user']
    cuisine: Cuisine | None = None
    cuisine_origin: Literal['suggested','agent','user'] = 'suggested'
    servings_estimated: bool = False
    nutrition: NutritionView


class RecipeList(BaseModel):
    items: list[RecipeCard]
    next_cursor: str | None
    total: int


class LineGroup(BaseModel):
    title: str | None
    lines: list[str]


class MediaView(BaseModel):
    id: UUID
    url: str
    thumbnail_url: str


class RecipeDetail(RecipeCard):
    recipe_version_id: UUID
    original_servings: str | None
    description: str | None
    prep_min: int | None
    cook_min: int | None
    ingredients: list[LineGroup]
    instructions: list[LineGroup]
    notes: str | None
    source_url: str | None
    # Only present when the displayed title was corrected.
    source_title: str | None
    source_label: str | None
    source_yield: str | None
    nutrition_raw: str | None
    warnings: list[str]
    needs_review: bool
    facts_revision: int
    questions: list[str]
    media: list[MediaView]


class ServingOverride(BaseModel):
    model_config = ConfigDict(extra='forbid')
    servings: str

    @field_validator('servings')
    @classmethod
    def positive_decimal(cls,value):
        if not re.fullmatch(r'\d+(?:\.\d+)?',value):
            raise ValueError('Use a decimal string with a point')
        number=Decimal(value)
        if not 0 < number < Decimal('10000000000') or len(value.partition('.')[2].rstrip('0')) > 4:
            raise ValueError('Use a positive serving amount representable as NUMERIC(14,4)')
        return value


class RecipePatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=1,strict=True)
    overrides: ServingOverride


class FactsBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0, strict=True)
    dish_types: list[DishType] = Field(min_length=1, max_length=7)
    treat: bool
    # Omitted keeps the cuisine. 'none' says that the dish belongs to no particular one.
    cuisine: Cuisine | Literal['none'] | None = None

    @field_validator('dish_types')
    @classmethod
    def unique_types(cls, values):
        if len(set(values)) != len(values):
            raise ValueError('Duplicate dish types')
        return values


class FactsView(BaseModel):
    """One row of the sorting list: enough to recognize and correct a recipe."""
    recipe_id: UUID
    title: str
    revision: int
    dish_types: list[DishType]
    treat: bool
    type_origin: Literal['suggested','agent','user']
    cuisine: Cuisine | None
    cuisine_origin: Literal['suggested','agent','user']
    servings_known: bool

from datetime import date
import re
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.modules.recipes.schemas import RecipeCard
from app.modules.rounds.matching import Choice, Status


class StrictBody(BaseModel):
    model_config = ConfigDict(extra='forbid')


class RoundCreate(StrictBody):
    week_start: date
    membership_ids: list[UUID] = Field(max_length=1000)
    recipe_ids: list[UUID] = Field(min_length=1,max_length=500)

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

    @field_validator('membership_ids','recipe_ids')
    @classmethod
    def unique_ids(cls,values):
        if len(set(values))!=len(values):
            raise ValueError('Duplicate IDs')
        return values


class ExpectedRevision(StrictBody):
    expected_revision: int = Field(ge=1,strict=True)


class RoundPatch(ExpectedRevision):
    membership_ids: list[UUID] = Field(max_length=1000)

    @field_validator('membership_ids')
    @classmethod
    def unique_ids(cls,values):
        if len(set(values))!=len(values):
            raise ValueError('Duplicate IDs')
        return values


class VoteBody(StrictBody):
    choice: Choice


class VoteView(BaseModel):
    recipe_id: UUID
    choice: Choice
    revision: int


class Progress(BaseModel):
    cast: int
    total: int
    complete: bool


class RoundSummary(BaseModel):
    id: UUID
    revision: int
    week_start: date
    state: Literal['draft','open','closed']


class RoundView(RoundSummary):
    membership_ids: list[UUID]
    recipes: list[RecipeCard]
    own_votes: dict[str,Choice]
    eligible: bool
    progress: Progress


class RecipeResult(BaseModel):
    recipe_id: UUID
    status: Status | None
    score: str | None


class RoundResults(BaseModel):
    progress: Progress
    items: list[RecipeResult]


class DeckGroup(BaseModel):
    dish_type: Literal['main','breakfast','snack','dessert']
    needed: int
    available: int
    without_servings: int
    recipes: list[RecipeCard]


class DeckSuggestion(BaseModel):
    week_start: date
    seed: int
    groups: list[DeckGroup]

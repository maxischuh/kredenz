from datetime import date
import re
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.modules.plans.schemas import NeedType, SwipeRange
from app.modules.recipes.schemas import DishType, RecipeCard
from app.modules.rounds.matching import Choice, Status


class StrictBody(BaseModel):
    model_config = ConfigDict(extra='forbid')


class RoundCreate(StrictBody):
    week_start: date
    # Without a choice everyone votes and Kredenz deals the recipes the week needs.
    membership_ids: list[UUID] | None = Field(default=None,max_length=1000)
    recipe_ids: list[UUID] | None = Field(default=None,min_length=1,max_length=500)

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
        if values is not None and len(set(values))!=len(values):
            raise ValueError('Duplicate IDs')
        return values


class ExpectedRevision(StrictBody):
    expected_revision: int = Field(ge=1,strict=True)


class WishBody(StrictBody):
    week_start: date
    recipe_id: UUID

    @field_validator('week_start')
    @classmethod
    def monday(cls,value):
        if value.weekday()!=0:
            raise ValueError('Week start must be Monday')
        return value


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
    """Complete means nobody has a card left, not that every card was voted on."""
    complete: bool
    waiting_for: list[UUID]


class RoundSummary(BaseModel):
    id: UUID
    revision: int
    week_start: date
    state: Literal['draft','open','closed']


class RoundGroup(BaseModel):
    dish_type: NeedType
    # Agreed wishes beyond the normal week raise this number.
    needed: int
    # Agreed by everyone. Other results stay hidden until the vote is complete.
    found: list[RecipeCard]


class DealtCard(BaseModel):
    dish_type: DishType
    recipe: RecipeCard


class OwnChoice(DealtCard):
    choice: Choice


class RoundView(RoundSummary):
    membership_ids: list[UUID]
    eligible: bool
    # vote: this person has cards. waiting: only others have. ready: the week is covered. short: the cards ran out.
    status: Literal['vote','waiting','ready','short']
    remaining: SwipeRange
    queue: list[DealtCard]
    groups: list[RoundGroup]
    own_choices: list[OwnChoice]
    progress: Progress
    more_available: bool


class WeekGoal(BaseModel):
    dish_type: NeedType
    needed: int
    available: int


class WeekPlan(BaseModel):
    id: UUID
    state: Literal['draft','confirmed']


class VotingWeek(BaseModel):
    """Everything needed to say whether this week still asks for a decision."""
    week_start: date
    goals: list[WeekGoal]
    swipes: SwipeRange
    without_servings: int
    plan: WeekPlan | None
    round: RoundView | None


class RecipeResult(BaseModel):
    recipe_id: UUID
    status: Status | None
    score: str | None


class RoundResults(BaseModel):
    progress: Progress
    items: list[RecipeResult]

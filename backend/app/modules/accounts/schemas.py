from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


AvatarColor = Literal['green', 'teal', 'blue', 'purple', 'pink', 'red', 'orange', 'gray']


class LoginInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    login: str = Field(min_length=1, max_length=200)


class UserInput(LoginInput):
    household_id: UUID | None = None


class HouseholdInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=200)
    timezone: str = Field(default='Europe/Berlin', min_length=1, max_length=100)


class SessionResult(BaseModel):
    user_id: UUID
    csrf_token: str


class UserResult(BaseModel):
    user_id: UUID
    login: str
    demo: bool = False


class HouseholdResult(BaseModel):
    demo: bool = False
    timezone: str
    id: UUID
    name: str


class AvatarInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    color: AvatarColor


class AvatarResult(BaseModel):
    color: AvatarColor
    picture_id: UUID | None


class MeResult(SessionResult):
    login: str
    avatar: AvatarResult
    # Colors of housemates. Empty when every color is in use, because then any may be shared.
    taken_colors: list[AvatarColor]
    ui_language: Literal['de', 'en']
    households: list[HouseholdResult]


class MemberResult(UserResult):
    membership_id: UUID
    avatar: AvatarResult


class AdminHousehold(HouseholdResult):
    members: list[MemberResult]


class MemberCreated(BaseModel):
    membership_id: UUID


class LanguageInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    ui_language: Literal['de', 'en']


class InstallationSettings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    default_language: Literal['de', 'en']


class LanguageResult(BaseModel):
    ui_language: Literal['de', 'en']

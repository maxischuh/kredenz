from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field


class ImportMessage(BaseModel):
    entry_index: int
    code: str
    severity: Literal['error','warning']
    params: dict = Field(default_factory=dict)


class ImportReport(BaseModel):
    import_id: UUID
    created: int
    updated: int
    unchanged: int
    failed: int
    warnings: int
    errors: list[ImportMessage]

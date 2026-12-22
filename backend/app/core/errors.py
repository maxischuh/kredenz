from fastapi import HTTPException
from pydantic import BaseModel, Field


def fail(status: int, code: str, message: str, field: str | None = None, params: dict | None = None):
    raise HTTPException(status, detail={"code": code, "field": field, "message": message, "params": params or {}})


class ErrorDetail(BaseModel):
    code: str
    field: str | None = None
    message: str
    params: dict = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: ErrorDetail

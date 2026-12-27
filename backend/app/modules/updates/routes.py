from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.core.auth import require_origin
from app.core.errors import ErrorResponse
from app.modules.updates import service

router = APIRouter(prefix='/api/v1/admin/updates', responses={status: {'model': ErrorResponse} for status in (403, 409, 502)})


class UpdateView(BaseModel):
    version: str
    # Null where the optional updater does not run, so an update needs the server's command line.
    state: Literal['idle', 'running', 'failed'] | None
    # The last lines of update.sh, in English, while it runs or after it failed.
    output: str


class NewestView(BaseModel):
    version: str
    newest: str
    page: str | None


def view(request, answer):
    state, output = answer or (None, '')
    return UpdateView(version=request.app.version, state=state, output=output)


# Like all of administration this needs no user.
@router.get('', response_model=UpdateView)
def read_update(request: Request):
    return view(request, service.progress(request.app.state.settings))


# Separate, because it asks GitHub: Kredenz contacts nobody unless a person wants to know.
@router.get('/newest', response_model=NewestView)
def find_newest(request: Request):
    newest, page = service.check(request.app.state.settings, request.app.version)
    return NewestView(version=request.app.version, newest=newest, page=page)


@router.post('', response_model=UpdateView, status_code=202, dependencies=[Depends(require_origin)])
def start_update(request: Request):
    return view(request, service.start(request.app.state.settings))

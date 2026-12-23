from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.auth import require_origin
from app.core.database import get_db
from app.core.errors import ErrorResponse
from app.modules.demo import service

router = APIRouter(prefix='/api/v1/admin/demo', responses={status: {'model': ErrorResponse} for status in (403, 409, 422, 503)})


class DemoStart(BaseModel):
    model_config = ConfigDict(extra='forbid')
    language: Literal['de', 'en']


class DemoView(BaseModel):
    """Who to open and which household to set up while the demo exists."""
    login: str | None
    household_id: UUID | None


def view(db):
    household = service.find(db)
    return DemoView(login=service.person(db).login_normalized if household else None, household_id=household.id if household else None)


# Like all of administration this needs no user.
@router.get('', response_model=DemoView)
def read_demo(db: Session = Depends(get_db, scope='function')):
    return view(db)


@router.post('', response_model=DemoView, status_code=201, dependencies=[Depends(require_origin)])
def start_demo(body: DemoStart, request: Request, db: Session = Depends(get_db, scope='function')):
    service.start(db, request.app.state.settings, body.language, request.app.state.clock)
    return view(db)


@router.delete('', status_code=204, dependencies=[Depends(require_origin)])
def stop_demo(request: Request, db: Session = Depends(get_db, scope='function')):
    service.stop(db, request.app.state.settings)

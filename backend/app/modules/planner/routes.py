from uuid import UUID
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from app.core.auth import MembershipContext, require_membership
from app.core.database import get_db
from app.core.errors import ErrorResponse
from app.modules.plans.schemas import PlanView
from . import service
from .schemas import ApplyVariant, VariantRequest, VariantResult

router = APIRouter(prefix='/api/v1/households/{household_id}/plans', responses={code: {'model': ErrorResponse} for code in (401,403,404,409,422,503)})


@router.post('/{plan_id}/variants', response_model=VariantResult)
def variants(plan_id: UUID, body: VariantRequest, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.generate(db, context, plan_id, body, request.app.state.clock())


@router.post('/{plan_id}/variants/{variant_id}/apply', response_model=PlanView)
def apply(plan_id: UUID, variant_id: UUID, body: ApplyVariant, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.apply(db, context, plan_id, variant_id, body, request.app.state.clock())

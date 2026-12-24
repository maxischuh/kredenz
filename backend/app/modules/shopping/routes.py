from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.core.auth import MembershipContext, require_membership
from app.core.database import get_db
from app.core.errors import ErrorResponse

from . import service, sync
from .schemas import CheckItemBody, ManualItemCreate, ManualItemPatch, ProductLocationBody, ProductLocationView, RecalculateBody, ShoppingItemView, ShoppingView, StoreCreate, StorePatch, StoreView

router = APIRouter(prefix='/api/v1/households/{household_id}', responses={code: {'model': ErrorResponse} for code in (401, 403, 404, 409, 422, 503)})


@router.get('/stores', response_model=list[StoreView])
def stores(context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.stores(db, context.household.id)


@router.post('/stores', response_model=StoreView, status_code=201)
def create_store(body: StoreCreate, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.create_store(db, context.household.id, body, request.app.state.clock())


@router.patch('/stores/{store_id}', response_model=StoreView)
def save_store(store_id: UUID, body: StorePatch, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_store(db, context.household.id, store_id, body, request.app.state.clock())


@router.put('/stores/{store_id}/products/{ingredient_id}', response_model=ProductLocationView)
def save_product(store_id: UUID, ingredient_id: UUID, body: ProductLocationBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_product(db, context.household.id, store_id, ingredient_id, body, request.app.state.clock())


@router.get('/plans/{plan_id}/shopping', response_model=ShoppingView)
def shopping(plan_id: UUID, store_id: UUID | None = None, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.view(db, context.household, plan_id, store_id)


@router.post('/plans/{plan_id}/shopping/recalculate', response_model=ShoppingView)
def recalculate(plan_id: UUID, body: RecalculateBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.recalculate(db, context.household, plan_id, body, request.app.state.clock())


@router.post('/shopping-items/manual', response_model=ShoppingItemView, status_code=201)
def create_manual(body: ManualItemCreate, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return sync.create_manual(db, context.household.id, context.membership.user_id, body, request.app.state.clock())


@router.patch('/shopping-items/{item_id}/manual', response_model=ShoppingItemView)
def patch_manual(item_id: UUID, body: ManualItemPatch, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.patch_manual(db, context.household.id, item_id, body, request.app.state.clock())


@router.delete('/shopping-items/{item_id}/manual', status_code=204)
def archive_manual(item_id: UUID, request: Request, expected_revision: int = Query(ge=1), context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    service.archive_manual(db, context.household.id, item_id, expected_revision, request.app.state.clock())
    return Response(status_code=204)


@router.patch('/shopping-items/{item_id}', response_model=ShoppingItemView)
def check_item(item_id: UUID, body: CheckItemBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return sync.check_item(db, context.household, context.membership.user_id, item_id, body, request.app.state.clock())

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.core.auth import MembershipContext, require_membership
from app.core.database import get_db
from app.core.errors import ErrorResponse
from app.core.errors import fail
from app.core.local_time import local_time_options
from app.modules.nutrition.schemas import IngredientView
from app.modules.nutrition.models import Ingredient
from app.modules.nutrition.service import ingredient_view

from . import service
from .schemas import (ComponentCreate, ComponentView, ConversionBody, ConversionView, IngredientCreate,
                      IngredientPatch, LotBody, PerishabilityBody, PerishabilityView, LotPatch, LotView, PurchaseMapping, RecipePurchaseView, ReserveBody, LocalTimeBody, LocalTimeView)

router = APIRouter(prefix='/api/v1/households/{household_id}', responses={code: {'model': ErrorResponse} for code in (401, 403, 404, 409, 422, 503)})


@router.post('/local-time-options', response_model=LocalTimeView)
def local_time(body: LocalTimeBody, context: MembershipContext = Depends(require_membership)):
    try:
        choices = local_time_options(body.local_time, context.household.timezone)
    except ValueError:
        fail(422, 'INVALID_LOCAL_TIME', 'Provide a valid household calendar date and local time.')
    return LocalTimeView(timezone=context.household.timezone, choices=choices)


@router.post('/ingredients', response_model=IngredientView, status_code=201)
def create_ingredient(body: IngredientCreate, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.create_ingredient(db, context.household.id, body, request.app.state.clock())


@router.get('/ingredients/{ingredient_id}', response_model=IngredientView)
def ingredient(ingredient_id: UUID, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return ingredient_view(db, service.scoped(db, Ingredient, context.household.id, ingredient_id))


@router.patch('/ingredients/{ingredient_id}', response_model=IngredientView)
def patch_ingredient(ingredient_id: UUID, body: IngredientPatch, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.patch_ingredient(db, context.household.id, ingredient_id, body, request.app.state.clock())


@router.get('/ingredients/{ingredient_id}/conversion', response_model=ConversionView | None)
def conversion(ingredient_id: UUID, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.conversion_view(service.get_conversion(db, context.household.id, ingredient_id))


@router.put('/ingredients/{ingredient_id}/conversion', response_model=ConversionView)
def save_conversion(ingredient_id: UUID, body: ConversionBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_conversion(db, context.household.id, ingredient_id, body, request.app.state.clock())


@router.get('/ingredients/{ingredient_id}/perishability', response_model=PerishabilityView | None)
def perishability(ingredient_id: UUID, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.perishability_view(service.get_perishability(db, context.household.id, ingredient_id))


@router.put('/ingredients/{ingredient_id}/perishability', response_model=PerishabilityView)
def save_perishability(ingredient_id: UUID, body: PerishabilityBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_perishability(db, context.household.id, ingredient_id, body, request.app.state.clock())


@router.get('/components', response_model=list[ComponentView])
def components(context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.list_components(db, context.household.id)


@router.post('/components', response_model=ComponentView, status_code=201)
def create_component(body: ComponentCreate, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.create_component(db, context.household.id, body, request.app.state.clock())


@router.get('/recipes/{recipe_id}/purchases', response_model=RecipePurchaseView)
def purchases(recipe_id: UUID, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.recipe_purchases(db, context.household.id, recipe_id)


@router.put('/recipe-ingredients/{line_id}/purchase', response_model=RecipePurchaseView)
def map_purchase(line_id: UUID, body: PurchaseMapping, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.map_purchase(db, context.household.id, line_id, body, request.app.state.clock())


@router.get('/lots', response_model=list[LotView])
def lots(context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.list_lots(db, context.household.id)


@router.post('/lots', response_model=LotView, status_code=201)
def create_lot(body: LotBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_lot(db, context.household.id, body, request.app.state.clock())


@router.put('/lots/{lot_id}', response_model=LotView)
def save_lot(lot_id: UUID, body: LotPatch, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_lot(db, context.household.id, body, request.app.state.clock(), lot_id)


@router.post('/lots/{lot_id}/reservations', response_model=LotView)
def reserve(lot_id: UUID, body: ReserveBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.reserve_lot(db, context.household, lot_id, body, request.app.state.clock())


@router.delete('/lots/{lot_id}/reservations/{allocation_id}', status_code=204)
def release(lot_id: UUID, allocation_id: UUID, request: Request, expected_revision: int = Query(ge=1), context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    service.release_reservation(db, context.household.id, lot_id, allocation_id, expected_revision, request.app.state.clock())
    return Response(status_code=204)

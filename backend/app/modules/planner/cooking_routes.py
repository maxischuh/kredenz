from datetime import date
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session
from app.core.auth import MembershipContext, require_membership
from app.core.database import get_db
from app.core.errors import ErrorResponse
from app.modules.nutrition.schemas import ActualConsumptionNutritionView
from app.modules.plans import service as plans
from . import cooking as service, cooking_schemas as s

router = APIRouter(prefix='/api/v1/households/{household_id}', responses={code: {'model': ErrorResponse} for code in (401,403,404,409,422,503)})


@router.get('/kitchen', response_model=s.KitchenView)
def kitchen(context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.kitchen(db, context.household.id)


@router.post('/kitchen/resources', response_model=s.ResourceView, status_code=201)
def create_resource(body: s.ResourceBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_resource(db, context.household.id, body, request.app.state.clock())


@router.put('/kitchen/resources/{resource_id}', response_model=s.ResourceView)
def update_resource(resource_id: UUID, body: s.ResourceUpdate, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_resource(db, context.household.id, body, request.app.state.clock(), resource_id)


@router.post('/kitchen/cooks', response_model=s.CookView, status_code=201)
def create_cook(body: s.CookBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_cook(db, context.household.id, body, request.app.state.clock())


@router.put('/kitchen/cooks/{cook_id}', response_model=s.CookView)
def update_cook(cook_id: UUID, body: s.CookUpdate, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_cook(db, context.household.id, body, request.app.state.clock(), cook_id)


@router.get('/recipe-versions/{recipe_version_id}/workflow', response_model=s.WorkflowView | None)
def workflow(recipe_version_id: UUID, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.workflow_view(db, service.workflow(db, context.household.id, recipe_version_id))


@router.put('/recipe-versions/{recipe_version_id}/workflow', response_model=s.WorkflowView)
def save_workflow(recipe_version_id: UUID, body: s.WorkflowBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_workflow(db, context.household.id, recipe_version_id, body, request.app.state.clock())


@router.get('/component-versions/{component_version_id}/workflow', response_model=s.ComponentWorkflowView | None)
def component_workflow(component_version_id: UUID, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.component_workflow_view(db, service.component_workflow(db, context.household.id, component_version_id))


@router.put('/component-versions/{component_version_id}/workflow', response_model=s.ComponentWorkflowView)
def save_component_workflow(component_version_id: UUID, body: s.ComponentWorkflowBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_component_workflow(db, context.household.id, component_version_id, body, request.app.state.clock())


@router.get('/plans/{plan_id}/timing', response_model=s.TimingView)
def timing(plan_id: UUID, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    plan = plans.get_plan(db, context.household.id, plan_id)
    return service.timing_view(service.timing(db, context.household.id, plan_id), plan)


@router.put('/plans/{plan_id}/timing', response_model=s.TimingView)
def save_timing(plan_id: UUID, body: s.TimingBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_timing(db, context, plan_id, body, request.app.state.clock())


@router.get('/plans/{plan_id}/schedule', response_model=s.ScheduleView)
def schedule(plan_id: UUID, request: Request, local_date: date | None = Query(default=None, alias='date'), context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.calculate(db, context, plan_id, local_date,now=request.app.state.clock())


@router.post('/kitchen/storage', response_model=s.StorageView, status_code=201)
def create_storage(body: s.StorageBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_storage(db, context.household.id, body, request.app.state.clock())


@router.put('/kitchen/storage/{storage_id}', response_model=s.StorageView)
def update_storage(storage_id: UUID, body: s.StorageUpdate, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_storage(db, context.household.id, body, request.app.state.clock(), storage_id)


@router.post('/kitchen/allergens', response_model=s.AllergenView, status_code=201)
def create_allergen(body: s.AllergenBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_allergen(db, context.household.id, body, request.app.state.clock())


@router.get('/kitchen/diner-requirements', response_model=list[s.RequirementView])
def diner_requirements(context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.requirements(db, context.household.id)


@router.put('/kitchen/diner-requirements', response_model=s.RequirementView)
def save_requirements(body: s.RequirementBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.save_requirement(db, context.household.id, body, request.app.state.clock())


@router.post('/plans/{plan_id}/cooking-release', response_model=s.ReleaseView)
def approve(plan_id: UUID, body: s.ReleaseBody, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.approve(db, context, plan_id, body, request.app.state.clock())


@router.get('/plans/{plan_id}/cooking-release', response_model=s.ReleaseView | None)
def cooking_release(plan_id: UUID, request: Request, context: MembershipContext = Depends(require_membership), db: Session = Depends(get_db, scope='function')):
    return service.release_view(db, context, plan_id,request.app.state.clock())


from . import actual, actual_schemas as actual_s


@router.post('/cooking/batches',response_model=actual_s.BatchView,status_code=201)
def complete_batch(body: actual_s.BatchBody,request: Request,context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return actual.complete(db,context,body,request.app.state.clock())


@router.get('/cooking/finished-food',response_model=list[actual_s.FinishedView])
def finished_food(context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return actual.finished(db,context.household.id)


@router.get('/productions/{production_id}/cooking-inputs',response_model=actual_s.CookingInputsView)
def suggested_inputs(production_id: UUID,request: Request,context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return actual.cooking_inputs(db,context.household.id,production_id,request.app.state.clock())


@router.get('/plans/{plan_id}/outcomes',response_model=list[actual_s.OutcomeView])
def plan_outcomes(plan_id: UUID,context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return actual.plan_outcomes(db,context.household.id,plan_id)


@router.get('/meal-events/{event_id}/outcome',response_model=actual_s.OutcomeView)
def meal_outcome(event_id: UUID,context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return actual.outcome_view(db,context.household.id,event_id)


@router.get('/meal-events/{event_id}/nutrition',response_model=ActualConsumptionNutritionView)
def meal_consumption_nutrition(event_id: UUID,context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return actual.consumption_nutrition(db,context.household.id,event_id)


@router.put('/meal-events/{event_id}/outcome',response_model=actual_s.OutcomeView)
def save_meal_outcome(event_id: UUID,body: actual_s.OutcomeBody,request: Request,context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return actual.save_outcome(db,context,event_id,body,request.app.state.clock())


@router.post('/meal-events/{event_id}/consumption',response_model=actual_s.OutcomeView,status_code=201)
def consume_meal(event_id: UUID,body: actual_s.ConsumptionBody,request: Request,context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return actual.consume(db,context,event_id,body,request.app.state.clock())


@router.get('/cooking/batches',response_model=list[actual_s.BatchRecordView])
def actual_batches(context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return actual.batches(db,context.household.id)


@router.put('/cooking/finished-food/{food_id}',response_model=actual_s.FinishedView)
def update_finished_food(food_id: UUID,body: actual_s.FoodUpdate,request: Request,context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return actual.update_food(db,context,food_id,body,request.app.state.clock())


@router.get('/cooking/finished-food/{food_id}/history',response_model=list[actual_s.FoodChangeView])
def finished_food_history(food_id: UUID,context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return actual.food_history(db,context.household.id,food_id)


from . import placements,placement_schemas


@router.get('/cooking/placements',response_model=list[placement_schemas.PlacementView])
def actual_placements(context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return placements.listing(db,context.household.id)


@router.put('/cooking/batches/{batch_id}/placement',response_model=placement_schemas.PlacementView)
def save_actual_placement(batch_id: UUID,body: placement_schemas.PlacementUpdate,request: Request,context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return placements.save(db,context,batch_id,body,request.app.state.clock())


@router.get('/cooking/batches/{batch_id}/placement/history',response_model=list[placement_schemas.PlacementChangeView])
def actual_placement_history(batch_id: UUID,context: MembershipContext = Depends(require_membership),db: Session = Depends(get_db,scope='function')):
    return placements.history(db,context.household.id,batch_id)

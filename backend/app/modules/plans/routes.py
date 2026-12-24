from uuid import UUID
from fastapi import APIRouter,Depends,Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.auth import MembershipContext,require_membership,require_origin
from app.core.database import get_db
from app.core.errors import ErrorResponse,fail
from app.modules.accounts.models import Household
from app.modules.accounts.service import lock_household
from app.modules.plans.models import Plan
from app.modules.plans import filling,needs,service
from app.modules.recipes.models import RecipeVersion
from app.modules.recipes.schemas import RecipeDetail
from app.modules.recipes.service import detail
from app.modules.plans.schemas import NeedsBody,NeedsView,PlanCreate,PlanPatch,PlanConfirm,PlanSummary,PlanView,ProductionSummary,SharedPart

router=APIRouter(prefix='/api/v1/households/{household_id}/plans',responses={code:{'model':ErrorResponse} for code in (401,403,404,409,422,503)})


@router.get('',response_model=list[PlanSummary])
def list_plans(context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return db.scalars(select(Plan).where(Plan.household_id==context.household.id).order_by(Plan.week_start.desc(),Plan.updated_at.desc(),Plan.id)).all()


@router.post('',status_code=201,response_model=PlanView)
def create(body:PlanCreate,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.create(db,context,body,request.app.state.clock())


@router.get('/{plan_id}',response_model=PlanView)
def read(plan_id:UUID,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.view(db,service.get_plan(db,context.household.id,plan_id))


@router.get('/{plan_id}/recipes',response_model=list[RecipeDetail])
def pinned_recipes(plan_id:UUID,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    """Every recipe of the plan in the version that was planned, e.g. to cook without a connection."""
    household=context.household.id;plan=service.get_plan(db,household,plan_id)
    versions=db.execute(select(RecipeVersion.recipe_id,RecipeVersion.id).where(RecipeVersion.household_id==household,
        RecipeVersion.id.in_({meal.recipe_version_id for meal in service.meals_for(db,plan) if meal.recipe_version_id})).order_by(RecipeVersion.id)).all()
    return [detail(db,request.app.state.settings,household,recipe_id,version_id) for recipe_id,version_id in versions]


@router.patch('/{plan_id}',response_model=PlanView)
def patch(plan_id:UUID,body:PlanPatch,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.patch(db,service.get_plan(db,context.household.id,plan_id),body,request.app.state.clock())


@router.post('/{plan_id}/confirm',response_model=PlanView)
def confirm(plan_id:UUID,body:PlanConfirm,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.confirm(db,service.get_plan(db,context.household.id,plan_id),body,request.app.state.clock())


@router.get('/{plan_id}/shared-parts',response_model=list[SharedPart])
def shared_parts(plan_id:UUID,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return filling.shared_parts(db,service.get_plan(db,context.household.id,plan_id))


needs_router=APIRouter(prefix='/api/v1/households/{household_id}/week-needs',responses={code:{'model':ErrorResponse} for code in (401,403,404,409,422,503)})


@needs_router.get('',response_model=NeedsView)
def read_needs(context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return needs.view(needs.read(db,context.household.id))


@needs_router.put('',response_model=NeedsView)
def save_needs(body:NeedsBody,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return needs.save(db,context.household.id,body,request.app.state.clock())


# Administration sets the amounts of every household and, like all of it, needs no user.
admin_needs_router=APIRouter(prefix='/api/v1/admin/households/{household_id}/week-needs',responses={code:{'model':ErrorResponse} for code in (403,404,409,422,503)})


@admin_needs_router.get('',response_model=NeedsView)
def admin_read_needs(household_id:UUID,db:Session=Depends(get_db,scope='function')):
    if db.get(Household,household_id) is None:fail(404,'NOT_FOUND','The household was not found.')
    return needs.view(needs.read(db,household_id))


@admin_needs_router.put('',response_model=NeedsView,dependencies=[Depends(require_origin)])
def admin_save_needs(household_id:UUID,body:NeedsBody,request:Request,db:Session=Depends(get_db,scope='function')):
    return needs.save(db,lock_household(db,household_id).id,body,request.app.state.clock())


production_router=APIRouter(prefix='/api/v1/households/{household_id}/productions',responses={code:{'model':ErrorResponse} for code in (401,403,404,503)})


@production_router.get('',response_model=list[ProductionSummary])
def list_productions(context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    from sqlalchemy import func
    from app.modules.plans.models import Production,PlannedMeal
    from app.modules.recipes.models import RecipeVersion
    from app.modules.recipes.nutrition import decimal_string
    from app.modules.plans.schemas import ProductionSummary
    rows=db.execute(select(Production,func.min(PlannedMeal.local_date)).join(PlannedMeal,(PlannedMeal.household_id==Production.household_id)&(PlannedMeal.production_id==Production.id)).join(Plan,(Plan.household_id==PlannedMeal.household_id)&(Plan.id==PlannedMeal.plan_id)).where(Production.household_id==context.household.id,Plan.state.in_(['draft','confirmed'])).group_by(Production.id).order_by(func.min(PlannedMeal.local_date).desc(),Production.id)).all()
    from decimal import Decimal
    from zoneinfo import ZoneInfo
    from app.modules.planner.actual_models import CookingBatch,FinishedFood
    remaining=dict(db.execute(select(FinishedFood.production_id,func.sum(FinishedFood.quantity)).where(FinishedFood.household_id==context.household.id,FinishedFood.status=='available',FinishedFood.quantity>0).group_by(FinishedFood.production_id)).all())
    def summary(production,first,current):
        left=remaining.get(production.id)
        return ProductionSummary(id=production.id,revision=production.revision,recipe_version_id=production.recipe_version_id,manual_title=production.manual_title,
            title=db.get(RecipeVersion,production.recipe_version_id).title if production.recipe_version_id else production.manual_title,
            yield_portions=decimal_string(production.yield_portions),actual_portions=decimal_string(production.actual_portions) if production.actual_portions is not None else None,
            first_consumption=first,remaining_portions=decimal_string(Decimal(left)) if left is not None else None,in_current_plan=current)
    result=[summary(production,first,True) for production,first in rows]
    # Cooked food that still exists but has no current meal stays pickable, so
    # an unplanned leftover is never lost when its original meal was removed.
    referenced={production.id for production,_ in rows}
    zone=ZoneInfo(context.household.timezone)
    orphans=[production_id for production_id in remaining if production_id not in referenced]
    if orphans:
        completed=dict(db.execute(select(CookingBatch.production_id,func.min(CookingBatch.completed_at)).where(CookingBatch.household_id==context.household.id,CookingBatch.production_id.in_(orphans)).group_by(CookingBatch.production_id)).all())
        for production in db.scalars(select(Production).where(Production.household_id==context.household.id,Production.id.in_(orphans))):
            result.append(summary(production,completed[production.id].astimezone(zone).date(),False))
        result.sort(key=lambda row:(-row.first_consumption.toordinal(),str(row.id)))
    return result

from datetime import date
from uuid import UUID
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.auth import MembershipContext, require_membership
from app.core.database import get_db
from app.core.errors import ErrorResponse, fail
from app.modules.recipes.schemas import RecipeDetail
from app.modules.recipes.service import detail
from app.modules.rounds.models import Round, RoundRecipe
from app.modules.plans import filling
from app.modules.plans.schemas import FilledPlan
from app.modules.rounds import service
from app.modules.rounds.schemas import ExpectedRevision, RoundCreate, RoundPatch, RoundResults, RoundSummary, RoundView, VoteBody, VoteView, VotingWeek, WishBody

router=APIRouter(prefix='/api/v1/households/{household_id}/rounds',responses={code:{'model':ErrorResponse} for code in (401,403,404,409,422,503)})


@router.get('',response_model=list[RoundSummary])
def list_rounds(context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return db.scalars(select(Round).where(Round.household_id==context.household.id).order_by(Round.week_start.desc(),Round.id)).all()


@router.post('',status_code=201,response_model=RoundView)
def create(body:RoundCreate,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.create(db,context,body,request.app.state.clock())


@router.get('/week',response_model=VotingWeek)
def voting_week(week_start:date,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    if week_start.weekday()!=0:
        fail(422,'INVALID_WEEK_START','Week start must be Monday.','week_start')
    return service.week(db,context,week_start)


@router.post('/wishes',response_model=RoundView)
def wish(body:WishBody,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.wish(db,context,body,request.app.state.clock())


@router.post('/{round_id}/more',response_model=RoundView)
def more(round_id:UUID,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.more(db,context,service.get_round(db,context.household.id,round_id),request.app.state.clock())


@router.post('/{round_id}/plan',status_code=201,response_model=FilledPlan)
def fill_week(round_id:UUID,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return filling.fill(db,context,service.get_round(db,context.household.id,round_id),request.app.state.clock())


@router.get('/{round_id}',response_model=RoundView)
def read(round_id:UUID,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.view(db,service.get_round(db,context.household.id,round_id),context.membership.id)


@router.patch('/{round_id}',response_model=RoundView)
def patch(round_id:UUID,body:RoundPatch,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.patch(db,context,service.get_round(db,context.household.id,round_id),body,request.app.state.clock())


@router.post('/{round_id}/close',response_model=RoundView)
def close(round_id:UUID,body:ExpectedRevision,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.close(db,context,service.get_round(db,context.household.id,round_id),body,request.app.state.clock())


@router.put('/{round_id}/votes/{recipe_id}',response_model=VoteView)
def vote(round_id:UUID,recipe_id:UUID,body:VoteBody,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.vote(db,context,service.get_round(db,context.household.id,round_id),recipe_id,body.choice,request.app.state.clock())


@router.delete('/{round_id}/votes/{recipe_id}',status_code=204)
def undo(round_id:UUID,recipe_id:UUID,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    service.vote(db,context,service.get_round(db,context.household.id,round_id),recipe_id,None,request.app.state.clock())
    return Response(status_code=204)


@router.get('/{round_id}/results',response_model=RoundResults)
def results(round_id:UUID,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.results(db,service.get_round(db,context.household.id,round_id))


@router.get('/{round_id}/recipes/{recipe_id}',response_model=RecipeDetail)
def pinned_recipe(round_id:UUID,recipe_id:UUID,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    service.get_round(db,context.household.id,round_id)
    included=db.scalar(select(RoundRecipe).where(RoundRecipe.household_id==context.household.id,RoundRecipe.round_id==round_id,RoundRecipe.recipe_id==recipe_id))
    if included is None:
        fail(404,'NOT_FOUND','The round recipe was not found.')
    return detail(db,request.app.state.settings,context.household.id,recipe_id,included.version_id)

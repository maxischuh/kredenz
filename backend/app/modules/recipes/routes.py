from uuid import UUID
from fastapi import APIRouter,Depends,Query,Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.auth import MembershipContext,require_membership
from app.core.database import get_db
from app.core.errors import ErrorResponse,fail
from app.core.storage import Storage
from app.modules.recipes import service
from app.modules.recipes.models import Media
from app.modules.recipes.search import Filters
from app.modules.recipes.schemas import Cuisine,DishType,FactsBody,FactsView,RecipeDetail,RecipeList,RecipePatch

router=APIRouter(prefix='/api/v1/households/{household_id}',dependencies=[],responses={code:{'model':ErrorResponse} for code in (401,403,404,409,422,503)})


@router.get('/recipes',response_model=RecipeList)
def recipes(context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function'),
            cursor:str|None=None,limit:int=Query(default=20,ge=1,le=100),dish_type:DishType|None=None,
            q:str=Query(default='',max_length=100),cuisine:Cuisine|None=None,max_min:int|None=Query(default=None,ge=1,le=100000)):
    return service.list_recipes(db,context.household.id,cursor,limit,Filters(q,dish_type,cuisine,max_min))


@router.get('/recipe-facts',response_model=list[FactsView])
def recipe_facts(context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.list_facts(db,context.household.id)


@router.put('/recipes/{recipe_id}/facts',response_model=FactsView)
def save_recipe_facts(recipe_id:UUID,body:FactsBody,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.save_facts(db,context.household.id,recipe_id,body,request.app.state.clock())


@router.get('/recipes/{recipe_id}',response_model=RecipeDetail)
def recipe(recipe_id:UUID,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.detail(db,request.app.state.settings,context.household.id,recipe_id)


@router.patch('/recipes/{recipe_id}',response_model=RecipeDetail)
def patch_recipe(recipe_id:UUID,body:RecipePatch,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.patch(db,request.app.state.settings,context.household.id,recipe_id,body,request.app.state.clock())


@router.get('/media/{media_id}', response_class=FileResponse, responses={200:{'content':{mime:{'schema':{'type':'string','format':'binary'}} for mime in ('image/jpeg','image/png')}}})
def media(media_id:UUID,request:Request,thumbnail:bool=False,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    item=db.scalar(select(Media).where(Media.household_id==context.household.id,Media.id==media_id))
    if item is None:
        fail(404,'NOT_FOUND','The image was not found.')
    try:
        path=Storage(request.app.state.settings.data_dir).path(item.thumbnail_key if thumbnail else item.storage_key)
        if not path.is_file():
            fail(404,'NOT_FOUND','The image was not found.')
    except ValueError:
        fail(404,'NOT_FOUND','The image was not found.')
    return FileResponse(path,media_type=item.mime)

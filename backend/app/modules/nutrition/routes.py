from uuid import UUID
from fastapi import APIRouter,Depends,Query,Request
from sqlalchemy.orm import Session
from app.core.auth import MembershipContext,require_membership
from app.core.database import get_db
from app.core.errors import ErrorResponse
from app.modules.nutrition import service
from app.modules.nutrition.effective import settings_view
from app.modules.nutrition.schemas import FoodSearch,FoodView,IngredientView,MappingPatch,RecipeNutrition,SourcePreferencePatch,TargetPatch,TargetView,SettingsPatch,SettingsView

router=APIRouter(prefix='/api/v1/households/{household_id}',responses={code:{'model':ErrorResponse} for code in (401,403,404,409,422,503)})


@router.get('/foods',response_model=FoodSearch)
def foods(q:str=Query(default='',max_length=200),cursor:str|None=Query(default=None,max_length=2000),limit:int=Query(default=20,ge=1,le=100),context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.search_foods(db,q,cursor,limit)


@router.get('/foods/{food_id}',response_model=FoodView)
def food(food_id:UUID,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.get_food(db,food_id)


@router.get('/ingredients',response_model=list[IngredientView])
def ingredients(q:str=Query(default='',max_length=200),context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.search_ingredients(db,context.household.id,q)


@router.get('/recipes/{recipe_id}/nutrition',response_model=RecipeNutrition)
def nutrition(recipe_id:UUID,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.nutrition_view(db,context.household.id,recipe_id)


@router.patch('/recipes/{recipe_id}/nutrition',response_model=RecipeNutrition)
def source_choices(recipe_id:UUID,body:SourcePreferencePatch,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.preferences(db,context.household.id,recipe_id,body,request.app.state.clock())


@router.put('/recipe-ingredients/{line_id}',response_model=RecipeNutrition)
def mapping(line_id:UUID,body:MappingPatch,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.map_line(db,context.household.id,line_id,body,request.app.state.clock())


@router.get('/nutrition-targets/me',response_model=TargetView)
def targets(context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.targets_view(db,context)


@router.patch('/nutrition-targets/me',response_model=TargetView)
def save_targets(body:TargetPatch,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.save_targets(db,context,body,request.app.state.clock())


@router.get('/nutrition-settings',response_model=SettingsView)
def settings(context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return settings_view(db,context.household.id)


@router.patch('/nutrition-settings',response_model=SettingsView)
def save_settings(body:SettingsPatch,request:Request,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return service.save_settings(db,context,body,request.app.state.clock())


from app.modules.nutrition.schemas import PersonalWeekNutrition
from app.modules.nutrition.weekly import personal_week


@router.get('/plans/{plan_id}/nutrition/me',response_model=PersonalWeekNutrition)
def weekly(plan_id:UUID,context:MembershipContext=Depends(require_membership),db:Session=Depends(get_db,scope='function')):
    return personal_week(db,context,plan_id)

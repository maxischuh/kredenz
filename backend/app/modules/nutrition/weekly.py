"""Personal planned intake; empty days remain visibly unrecorded, never assumed zero."""
from datetime import timedelta
from decimal import Decimal,localcontext
from sqlalchemy import select
from app.modules.accounts.models import Membership
from app.modules.recipes.models import Recipe,RecipeVersion
from app.modules.recipes.nutrition import decimal_string
from app.modules.plans.service import get_plan,meals_for,diners_for
from app.modules.nutrition.calculations import METRICS,total_intake,intake
from app.modules.nutrition.effective import recipe_nutrition,recipe_parts,settings_view,add_scores
from app.modules.nutrition.service import targets_view
from app.modules.nutrition.schemas import NutritionView,NutrientSource,IntakeCoverage,PersonalMealNutrition,PersonalDayNutrition,PersonalWeekNutrition


def serving_values(effective):
    """Verified per-serving values only; unverified, mixed-basis or unknown metrics stay None."""
    return {metric:Decimal(getattr(effective,metric)) if getattr(effective,metric) is not None and effective.metric_sources.get(metric) and effective.metric_sources[metric].verified and effective.metric_sources[metric].basis=='serving' else None for metric in METRICS}


def summarize(meals,settings,basis,estimated=False):
    totals=total_intake(meals);view=NutritionView(source='planned_intake',basis=basis,estimated=estimated)
    coverage={};known={}
    with localcontext() as context:
        context.prec=40
        for metric in METRICS:
            count=sum(meal.get(metric) is not None for meal in meals)
            coverage[metric]=IntakeCoverage(known_meals=count,total_meals=len(meals),complete=bool(meals) and count==len(meals))
            known[metric]=decimal_string(sum((meal[metric] for meal in meals if meal.get(metric) is not None),Decimal(0))) if count else None
            setattr(view,metric,decimal_string(totals[metric]))
            view.metric_sources[metric]=NutrientSource(source='calculated' if totals[metric] is not None else 'unknown',source_version=None,basis=basis,verified=totals[metric] is not None)
    count=sum(value is not None for value in totals.values())
    view.status='complete' if count==len(METRICS) else 'partial' if count else 'unknown'
    return add_scores(view,settings),coverage,known


def progress(totals,targets,days=1):
    result={metric:None for metric in METRICS}
    with localcontext() as context:
        context.prec=40
        for metric in ('kcal','protein_g','fibre_g'):
            target=getattr(targets,metric)
            value=getattr(totals,metric)
            if target is not None and value is not None:result[metric]=decimal_string(Decimal(value)/(Decimal(target)*days))
    return result


def personal_week(db,context,plan_id):
    plan=get_plan(db,context.household.id,plan_id)
    settings=settings_view(db,context.household.id);targets=targets_view(db,context)
    own_memberships=set(db.scalars(select(Membership.id).where(Membership.household_id==context.household.id,Membership.user_id==context.membership.user_id)))
    accepted={item['production_id']:item['base_servings'] for item in plan.confirmed_snapshot['productions']} if plan.confirmed_snapshot else {}
    grouped={};cache={};all_values=[];estimated_days=set()
    for meal in meals_for(db,plan):
        diner=next((diner for diner in diners_for(db,meal) if diner.membership_id in own_memberships),None)
        if diner is None:continue
        warnings=[];values={metric:None for metric in METRICS}
        title=meal.manual_title
        if meal.recipe_version_id:
            version=db.get(RecipeVersion,meal.recipe_version_id);record=db.get(Recipe,version.recipe_id);title=version.title
            if version.id not in cache:
                effective,_,_,_=recipe_nutrition(db,record,version)
                base=recipe_parts(db,record,version)[2]
                cache[version.id]=(effective,base)
            effective,base=cache[version.id]
            prior=accepted.get(str(meal.production_id))
            changed=str(meal.production_id) in accepted and (base is None or prior is None or base!=Decimal(prior))
            if changed:warnings.append('NUTRITION_PLAN_BASIS_CHANGED')
            else:
                source=serving_values(effective)
                values=intake(source,diner.portions)
                if effective.estimated:estimated_days.add(meal.local_date)
                if any(value is None for value in values.values()):warnings.append('NUTRITION_INCOMPLETE_MEAL')
        else:warnings.append('MANUAL_MEAL')
        all_values.append(values)
        item=PersonalMealNutrition(meal_id=meal.id,title=title,slot=meal.slot,portions=decimal_string(diner.portions),
            values={metric:decimal_string(value) for metric,value in values.items()},warnings=warnings)
        grouped.setdefault(meal.local_date,[]).append((item,values))
    days=[]
    for offset in range(7):
        day=plan.week_start+timedelta(days=offset);entries=grouped.get(day,[])
        totals,coverage,known=summarize([values for _,values in entries],settings,'daily_intake',day in estimated_days)
        status='empty' if not entries else 'complete' if all(item.complete for item in coverage.values()) else 'partial'
        days.append(PersonalDayNutrition(local_date=day.isoformat(),status=status,meals=[item for item,_ in entries],totals=totals,known_totals=known,coverage=coverage,target_progress=progress(totals,targets)))
    totals,coverage,known=summarize(all_values,settings,'weekly_intake',bool(estimated_days))
    planned=sum(day.status!='empty' for day in days);complete=sum(day.status=='complete' for day in days)
    return PersonalWeekNutrition(plan_id=plan.id,week_start=plan.week_start.isoformat(),status='empty' if planned==0 else 'complete' if complete==7 else 'partial',
        days=days,totals=totals,known_totals=known,coverage=coverage,planned_days=planned,complete_days=complete,targets=targets,target_progress=progress(totals,targets,7))

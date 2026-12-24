import type {components} from '../../api/schema';

type Plan=components['schemas']['PlanView'];type Meal=components['schemas']['MealView'];type Body=components['schemas']['MealInput'];
export type Change={meals?:Body[];locks?:Record<string,boolean>;removed_meal_ids?:string[]};

const daysBetween=(from:string,to:string)=>Math.round((Date.parse(to)-Date.parse(from))/86_400_000);
const later=(day:string,days:number)=>new Date(Date.parse(day)+days*86_400_000).toISOString().slice(0,10);
export function bodyOf({id,slot,local_date,production_id,recipe_version_id,manual_title,locked,diners}:Meal):Body{
  return {id,slot,local_date,production_id,recipe_version_id,manual_title,locked,diners};
}

/** The dinner a lunch is left over from: the same dish cooked one or two evenings before. */
export function sourceOf(lunch:Meal,meals:Meal[]):Meal|undefined{
  if(lunch.slot!=='lunch')return undefined;
  return meals.filter(meal=>meal.slot==='dinner'&&meal.production_id===lunch.production_id&&[1,2].includes(daysBetween(meal.local_date,lunch.local_date)))
    .sort((a,b)=>b.local_date.localeCompare(a.local_date))[0];
}
/** The dish whose leftovers suit a lunch on this day: from the evening before, otherwise from the one before that. */
export function leftoverFor(day:string,meals:Meal[]):Meal|undefined{
  for(const back of [1,2]){
    const evening=meals.filter(meal=>meal.slot==='dinner'&&daysBetween(meal.local_date,day)===back);
    if(evening.length)return evening.find(meal=>isMain(meal,meals))??evening[0];
  }
}
/** Side dishes share an evening with the dish that leaves lunch, or stand after it. */
function isMain(meal:Meal,meals:Meal[]){
  const together=meals.filter(other=>other.local_date===meal.local_date&&other.slot===meal.slot);
  const leaves=together.filter(other=>meals.some(lunch=>lunch.slot==='lunch'&&lunch.production_id===other.production_id));
  return leaves.length?leaves.includes(meal):together[0]===meal;
}
/** The meal that makes room when another one moves to this day. */
export function partnerOf(moved:Meal,day:string,meals:Meal[]):Meal|undefined{
  return day===moved.local_date?undefined:meals.find(meal=>meal.local_date===day&&meal.slot===moved.slot&&!meal.locked&&isMain(meal,meals)===isMain(moved,meals));
}

/**
 * Moves a meal to another day. A meal of the same kind there takes its old place. Lunches made
 * from a moved dinner keep their day and people and get the dish that is now cooked before them.
 */
export function rearranged(plan:Pick<Plan,'week_start'|'meals'>,moved:Meal,day:string):Meal[]{
  const {meals,week_start}=plan;const changed=new Map<string,Meal>();
  const now=()=>meals.map(meal=>changed.get(meal.id)??meal);
  const partner=partnerOf(moved,day,meals);
  changed.set(moved.id,{...moved,local_date:day});
  if(partner)changed.set(partner.id,{...partner,local_date:moved.local_date});
  if(moved.slot!=='dinner')return [...changed.values()];
  const serve=(lunch:Meal,{production_id,recipe_version_id,manual_title,title}:Meal)=>changed.set(lunch.id,{...lunch,production_id,recipe_version_id,manual_title,title});
  for(const lunch of meals.filter(meal=>meal.slot==='lunch'&&!meal.locked)){
    const source=sourceOf(lunch,meals);
    if(source?.id!==moved.id&&(!partner||source?.id!==partner.id))continue;
    const other=source!.id===moved.id?partner:moved;
    if(other){serve(lunch,other);continue;}
    // The old evening is empty now, so the leftovers go with the dish where there is room.
    const next=later(day,daysBetween(moved.local_date,lunch.local_date));
    if(daysBetween(week_start,next)<7&&!now().some(meal=>meal.slot==='lunch'&&meal.local_date===next&&meal.id!==lunch.id)){changed.set(lunch.id,{...lunch,local_date:next});continue;}
    const earlier=leftoverFor(lunch.local_date,now());if(earlier)serve(lunch,earlier);
  }
  return [...changed.values()];
}

/** The plan as it will look once the server has saved a change. */
export function applied(plan:Plan,change:Change):Plan{
  const bodies=new Map(change.meals?.map(body=>[body.id,body]));
  const meals=plan.meals.filter(meal=>!change.removed_meal_ids?.includes(meal.id)).map(meal=>{
    const body=bodies.get(meal.id);const locked=change.locks?.[meal.id]??meal.locked;
    if(!body)return locked===meal.locked?meal:{...meal,locked};
    const title=plan.meals.find(other=>other.production_id===body.production_id)?.title??meal.title;
    return {...meal,title,local_date:body.local_date,production_id:body.production_id!,recipe_version_id:body.recipe_version_id??null,manual_title:body.manual_title??null,locked};
  });
  return {...plan,meals};
}
/** Whether a change still means the same after someone else saved: its own meals look as they did. */
export function stillFits(change:Change,before:Plan,fresh:Plan){
  const ids=[...(change.meals??[]).map(body=>body.id),...Object.keys(change.locks??{}),...(change.removed_meal_ids??[])];
  const look=(plan:Plan,id?:string|null)=>JSON.stringify(plan.meals.filter(meal=>meal.id===id).map(meal=>({...bodyOf(meal),title:meal.title})));
  return fresh.state===before.state&&ids.every(id=>look(before,id)===look(fresh,id)&&fresh.meals.some(meal=>meal.id===id));
}

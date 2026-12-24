import {ApiError,apiRequest} from '../api/client';
import type {components} from '../api/schema';
import {addDays,mondayForInstant} from '../i18n/format';
import {getReach} from './connection';
import {activeScope,trimCopies} from './storage';

type Schemas=components['schemas'];
/**
 * Reads what everyday use needs, so that a phone holds a current copy before the
 * connection is lost. Every read is saved by `apiRequest`; requests run one at a
 * time to leave the server free for the visible screen.
 */
export async function prepareOffline(household:string,timezone:string,signal:AbortSignal){
 const root='/households/'+household;
 async function read<T>(path:string):Promise<T|null>{
  if(getReach()!=='online')throw new ApiError(0,'NETWORK_ERROR');
  try{return await apiRequest<T>(root+path,{signal});}
  catch(error){if(error instanceof ApiError&&error.status!==0&&error.status!==401)return null;throw error;}
 }
 const plans=await read<Schemas['PlanSummary'][]>('/plans')??[];await read('/members');
 const batches=await read<Schemas['ProductionSummary'][]>('/productions')??[];await read('/cooking/finished-food');await read('/lots');
 const monday=mondayForInstant(new Date(),timezone);
 const current=plans.filter(plan=>plan.state==='confirmed'&&plan.week_start>=monday).slice(-3);
 for(const id of new Set([...plans.slice(0,1),...current].map(plan=>plan.id))){
  const plan=await read<Schemas['PlanView']>('/plans/'+id);if(!plan)continue;
  if(plan.meals.some(meal=>meal.recipe_version_id))await read(`/plans/${id}/recipes`);
  if(plan.state!=='confirmed')continue;
  await read(`/plans/${id}/outcomes`);
  for(const production of new Set(plan.meals.map(meal=>meal.production_id)))
   if(batches.some(batch=>batch.id===production&&batch.actual_portions===null))await read(`/productions/${production}/cooking-inputs`);
 }
 // The week view lists the votes, Discover shows this week and the next.
 await read('/rounds');for(const week of [monday,addDays(monday,7)])await read('/rounds/week?week_start='+week);
 const scope=activeScope(household);if(scope)await trimCopies(scope);
}

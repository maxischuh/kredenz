import {ApiError,apiRequest} from '../api/client';
import type {components} from '../api/schema';
import {randomUUID} from '../uuid';
import {localFood,type Action,type Choice} from './actions';

type Schemas=components['schemas'];
export const ownChoice=(round:Schemas['RoundView'],recipe:string):Choice|null=>round.own_choices.find(item=>item.recipe.id===recipe)?.choice??null;
/** Queued entries wait at most this long for an answer before they are retried later. */
export const sendWait=15_000;
export function requestFor(action:Action):{path:string;method:string;body?:string}{
 const write=(path:string,method:string,body:object)=>({path,method,body:JSON.stringify({client_operation_id:action.id,...body})});
 switch(action.kind){
  case 'manual_item':return write('/shopping-items/manual','POST',action.body);
  case 'cooked':return write('/cooking/batches','POST',action.body);
  case 'eaten':return write(`/meal-events/${action.event}/consumption`,'POST',action.body);
  case 'outcome':return write(`/meal-events/${action.event}/outcome`,'PUT',action.body);
  case 'vote':{const path=`/rounds/${action.round}/votes/${action.recipe}`;return action.choice===null?{path,method:'DELETE'}:{path,method:'PUT',body:JSON.stringify({choice:action.choice})};}
 }
}
export async function sendAction(root:string,action:Action,csrf:string):Promise<unknown>{
 if(action.kind==='vote'){
  // Votes have no operation history. Only this person can change them, so a value this
  // device never saw means a newer choice was made on another one.
  const round=await apiRequest<Schemas['RoundView']>(root+'/rounds/'+action.round,{},undefined,{live:true,wait:sendWait});
  const current=ownChoice(round,action.recipe);if(current===action.choice)return null;
  if(!action.known.includes(current))throw new ApiError(409,'VOTE_CHANGED');
 }
 const {path,...options}=requestFor(action);return apiRequest(root+path,options,csrf,{wait:sendWait});
}

/** Reads the current shared state and returns the same entry as a new operation based on it. */
export async function rebase(root:string,action:Action):Promise<Action>{
 const read=<T,>(path:string)=>apiRequest<T>(root+path,{},undefined,{live:true,wait:sendWait});
 function found<T>(value:T|undefined):T{if(!value)throw new ApiError(404,'NOT_FOUND');return value;}
 const {sequence:_,error:_error,reasons:_reasons,...kept}=action;const fresh={...kept,id:randomUUID(),attempted:false,status:'queued' as const};
 switch(fresh.kind){
  case 'manual_item':return fresh;
  case 'vote':{const round=await read<Schemas['RoundView']>('/rounds/'+fresh.round);return {...fresh,known:[ownChoice(round,fresh.recipe)]};}
  case 'cooked':{const [batches,lots]=await Promise.all([read<Schemas['ProductionSummary'][]>('/productions'),read<Schemas['LotView'][]>('/lots')]);
   return {...fresh,body:{...fresh.body,expected_revision:found(batches.find(batch=>batch.id===fresh.body.production_id)).revision,
    inputs:fresh.body.inputs.map(input=>({...input,expected_revision:found(lots.find(lot=>lot.id===input.lot_id)).revision}))}};}
  case 'eaten':case 'outcome':{
   const outcome=found((await read<Schemas['OutcomeView'][]>(`/plans/${fresh.plan}/outcomes`)).find(value=>value.event_id===fresh.event));
   if(fresh.kind==='outcome')return {...fresh,body:{...fresh.body,expected_revision:outcome.revision}};
   if(fresh.body.food_id.startsWith(localFood('')))return {...fresh,body:{...fresh.body,expected_outcome_revision:outcome.revision}};
   const food=found((await read<Schemas['FinishedView'][]>('/cooking/finished-food')).find(value=>value.id===fresh.body.food_id));
   return {...fresh,body:{...fresh.body,expected_revision:food.revision,expected_outcome_revision:outcome.revision}};
  }
 }
}

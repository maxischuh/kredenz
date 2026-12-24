import type {components} from '../api/schema';
import {localFood,runnable,type Action} from './actions';

type Batch=components['schemas']['ProductionSummary'];type Food=components['schemas']['FinishedView'];
type Outcome=components['schemas']['OutcomeView'];type Lot=components['schemas']['LotView'];type Round=components['schemas']['RoundView'];

/** Adds canonical non-negative decimals exactly; a subtraction never goes below zero. */
export function combine(first:string,second:string,sign:1|-1=1):string{
 const digits=Math.max(...[first,second].map(value=>value.split('.')[1]?.length??0));
 const scaled=(value:string)=>{const [whole,fraction='']=value.split('.');return BigInt(whole+fraction.padEnd(digits,'0'));};
 const total=scaled(first)+BigInt(sign)*scaled(second);if(total<=0n)return '0';
 const text=total.toString().padStart(digits+1,'0');const fraction=digits?text.slice(-digits).replace(/0+$/,''):'';
 return (digits?text.slice(0,-digits):text)+(fraction?'.'+fraction:'');
}

/** Shows saved entries as if the server had accepted them, including the revisions it will assign. */
export function projectBatches(values:Batch[],actions:Action[]){
 return runnable(actions).reduce((all,action)=>action.kind!=='cooked'?all:all.map(batch=>batch.id===action.body.production_id?
  {...batch,revision:batch.revision+1,actual_portions:combine(batch.actual_portions??'0',action.body.actual_quantity)}:batch),values);
}
export function projectLots(values:Lot[],actions:Action[]){
 return runnable(actions).reduce((all,action)=>action.kind!=='cooked'?all:all.map(lot=>{
  const input=action.body.inputs.find(value=>value.lot_id===lot.id);if(!input)return lot;
  const quantity=combine(lot.quantity,input.quantity,-1);return {...lot,revision:lot.revision+1,quantity,status:quantity==='0'?'consumed':lot.status};
 }),values);
}
export function projectFoods(values:Food[],actions:Action[]){
 return runnable(actions).reduce((all,action)=>{
  if(action.kind==='cooked'&&Number(action.body.actual_quantity)>0)return [{id:localFood(action.ref),revision:1,production_id:action.body.production_id,batch_id:action.ref,
   quantity:combine(action.body.actual_quantity,'0'),status:action.body.status??'available',history:action.body.output as Food['history']},...all];
  if(action.kind==='eaten')return all.map(food=>{if(food.id!==action.body.food_id)return food;
   const quantity=combine(food.quantity,action.body.quantity,-1);return {...food,revision:food.revision+1,quantity,status:quantity==='0'?'consumed':food.status};});
  return all;
 },values);
}
export function projectOutcomes(values:Outcome[],actions:Action[]){
 return runnable(actions).reduce((all,action)=>action.kind!=='eaten'&&action.kind!=='outcome'?all:all.map(outcome=>outcome.event_id!==action.event?outcome:
  action.kind==='outcome'?{...outcome,revision:outcome.revision+1,closed:action.body.closed}:
  {...outcome,revision:outcome.revision+1,closed:action.body.close_meal??true,consumed_quantity:combine(outcome.consumed_quantity,action.body.quantity)}),values);
}
/** Own waiting votes count at once. Which card would follow is the server's decision, so only dealt cards remain. */
export function projectRound(round:Round,actions:Action[]):Round{
 const cards=[...round.queue,...round.own_choices];let {queue,own_choices:own}=round;
 for(const action of runnable(actions)){
  if(action.kind!=='vote'||action.round!==round.id)continue;const choice=action.choice;
  const card=cards.find(item=>item.recipe.id===action.recipe);own=own.filter(item=>item.recipe.id!==action.recipe);queue=queue.filter(item=>item.recipe.id!==action.recipe);
  if(!card)continue;const {dish_type,recipe}=card;
  if(choice===null)queue=[{dish_type,recipe},...queue];else own=[{dish_type,recipe,choice},...own];
 }
 const cast=own.length-round.own_choices.length;const left=(value:number)=>Math.max(queue.length,value-cast);
 return queue===round.queue&&own===round.own_choices?round:{...round,queue,own_choices:own,remaining:{least:left(round.remaining.least),most:left(round.remaining.most)}};
}

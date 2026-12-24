import {describe,expect,it} from 'vitest';
import {ApiError} from '../api/client';
import {localFood,replayActions,runnable,type Action,type ActionStore} from './actions';
import {combine,projectBatches,projectFoods,projectLots,projectOutcomes,projectRound} from './projection';

const base={scope:'user:household',createdAt:'2027-01-04T18:00:00.000Z',attempted:false,status:'queued' as const,label:'Synthetic meal',plan:'plan'};
const at='2027-01-04T18:00:00.000Z';
const cooked=(sequence:number,ref:string,extra:Partial<Action>={})=>({...base,sequence,id:ref,ref,kind:'cooked',touches:['production:p','lot:l','food:'+localFood(ref)],
 body:{production_id:'p',expected_revision:1,prepared_at:at,completed_at:at,actual_quantity:'4',unit:'count',inputs:[{lot_id:'l',expected_revision:3,quantity:'200.5'}],inputs_unrecorded:false,status:'available',output:{prepared_at:at,available_at:at}},...extra}) as Action;
const eaten=(sequence:number,food:string,event='e',extra:Partial<Action>={})=>({...base,sequence,id:'eaten-'+sequence,ref:'eaten-'+sequence,kind:'eaten',event,touches:['event:'+event,'food:'+food],
 body:{food_id:food,expected_revision:1,expected_outcome_revision:0,quantity:'1.5',at,close_meal:true},...extra}) as Action;
const vote=(sequence:number,choice:'yes'|'no'|null,recipe='r')=>({...base,sequence,id:'vote-'+sequence,ref:'vote-'+sequence,kind:'vote',round:'round',recipe,choice,known:[null],touches:['vote:round:'+recipe]}) as Action;
function memory(initial:Action[]){
 let rows=structuredClone(initial);
 const store:ActionStore={read:async()=>structuredClone(rows),
  change:async(sequence,changes)=>{const found=rows.some(row=>row.sequence===sequence);rows=rows.map(row=>row.sequence===sequence?{...row,...changes} as Action:row);return found;},
  complete:async(action,result)=>{rows=rows.filter(row=>row.sequence!==action.sequence);
   if(action.kind==='cooked')rows=rows.map(row=>row.kind==='eaten'&&row.body.food_id===localFood(action.ref)?{...row,body:{...row.body,food_id:(result as {food_id:string}).food_id}}:row);}};
 return {store,rows:()=>rows,drop:(sequence:number)=>{rows=rows.filter(row=>row.sequence!==sequence);}};
}
describe('everyday entries saved on the device',()=>{
 it('sends cooking before eating and completes the food that only existed locally',async()=>{
  const {store,rows}=memory([cooked(1,'c'),eaten(2,localFood('c'))]);const sent:Action[]=[];
  expect(await replayActions(store,async action=>{sent.push(action);return {food_id:'server-food'};})).toBe(2);
  expect(sent.map(action=>action.kind)).toEqual(['cooked','eaten']);
  expect(sent[1].kind==='eaten'&&sent[1].body.food_id).toBe('server-food');expect(rows()).toEqual([]);
 });
 it('keeps an uncertain entry unchanged and stops, because later ones could overtake it',async()=>{
  for(const error of [new ApiError(0,'NETWORK_ERROR'),new ApiError(503,'DATABASE_UNAVAILABLE'),new ApiError(429,'unknown'),new ApiError(403,'INVALID_CSRF')]){
   const {store,rows}=memory([cooked(1,'c'),vote(2,'yes')]);let calls=0;
   expect(await replayActions(store,async()=>{calls+=1;throw error;})).toBe(0);
   expect(calls).toBe(1);expect(rows()[0]).toEqual({...cooked(1,'c'),attempted:true});expect(rows()).toHaveLength(2);
  }
 });
 it('holds a conflict with everything that builds on it while unrelated entries continue',async()=>{
  const {store,rows}=memory([cooked(1,'c'),eaten(2,localFood('c')),eaten(3,'other','e'),vote(4,'no')]);const sent:number[]=[];
  await replayActions(store,async action=>{sent.push(action.sequence!);if(action.kind==='cooked')throw new ApiError(409,'ACTUAL_SAFETY_CONFLICT',{},['CONSUMPTION']);return null;});
  // Entry 3 shares its meal with the held entry 2 and therefore waits as well.
  expect(sent).toEqual([1,4]);expect(rows().map(row=>[row.sequence,row.status])).toEqual([[1,'conflict'],[2,'queued'],[3,'queued']]);
  expect(rows()[0].reasons).toEqual(['CONSUMPTION']);expect(runnable(rows())).toEqual([]);
 });
 it('does not send an entry removed in the meantime or continue for another account',async()=>{
  const first=memory([vote(1,'yes'),vote(2,'no','s')]);const read=first.store.read;let dropped=false;
  first.store.read=async()=>{const rows=await read();if(!dropped){dropped=true;first.drop(1);}return rows;};
  let calls=0;await replayActions(first.store,async()=>{calls+=1;return null;});expect(calls).toBe(0);
  const second=memory([vote(1,'yes'),vote(2,'no','s')]);let active=true;
  await replayActions(second.store,async()=>{active=false;return null;},()=>active);expect(second.rows()).toHaveLength(2);
 });
});
describe('projection of saved entries',()=>{
 it('adds and subtracts decimals exactly and never goes below zero',()=>{
  expect(combine('0.1','0.2')).toBe('0.3');expect(combine('1000','200.5',-1)).toBe('799.5');expect(combine('1','1.0000',-1)).toBe('0');expect(combine('1','2',-1)).toBe('0');expect(combine('99.95','0.05')).toBe('100');expect(combine('10','0')).toBe('10');
 });
 it('predicts the state and revisions the server assigns to cooking and eating',()=>{
  const actions=[cooked(1,'c'),eaten(2,localFood('c'))];
  const [batch]=projectBatches([{id:'p',revision:1,actual_portions:null}] as never,actions);expect([batch.revision,batch.actual_portions]).toEqual([2,'4']);
  const [lot]=projectLots([{id:'l',revision:3,quantity:'500',status:'available'}] as never,actions);expect([lot.revision,lot.quantity,lot.status]).toEqual([4,'299.5','available']);
  const [food]=projectFoods([],actions);expect([food.id,food.revision,food.quantity,food.status]).toEqual([localFood('c'),2,'2.5','available']);
  expect(projectOutcomes([{event_id:'e',revision:0,closed:false,consumed_quantity:'0'}],actions)).toEqual([{event_id:'e',revision:1,closed:true,consumed_quantity:'1.5'}]);
 });
 it('leaves out conflicting entries and what depends on them',()=>{
  const actions=[cooked(1,'c',{status:'conflict'}),eaten(2,localFood('c'))];
  expect(projectFoods([],actions)).toEqual([]);expect(projectOutcomes([{event_id:'e',revision:0,closed:false,consumed_quantity:'0'}],actions)[0].closed).toBe(false);
 });
 it('moves cards with a waiting vote to the own choices, and back when a vote is withdrawn',()=>{
  const card=(id:string)=>({dish_type:'main',recipe:{id}});
  const round={id:'round',queue:[card('r'),card('s')],own_choices:[{...card('t'),choice:'no'}],remaining:{least:2,most:5}} as never;
  const voted=projectRound(round,[vote(1,'yes')]);
  expect([voted.queue.map(item=>item.recipe.id),voted.own_choices.map(item=>[item.recipe.id,item.choice]),voted.remaining]).toEqual([['s'],[['r','yes'],['t','no']],{least:1,most:4}]);
  const undone=projectRound(round,[vote(1,null,'t')]);
  expect([undone.queue.map(item=>item.recipe.id),undone.own_choices,undone.remaining]).toEqual([['t','r','s'],[],{least:3,most:6}]);
  expect(projectRound(round,[])).toBe(round);expect(projectRound(round,[vote(1,'no','unknown')]).queue).toHaveLength(2);
 });
});

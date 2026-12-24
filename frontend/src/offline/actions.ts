import {ApiError} from '../api/client';
import type {components} from '../api/schema';

export type Choice=components['schemas']['VoteBody']['choice'];
/** One everyday entry recorded on this device and sent later. */
export type Action={
 sequence?:number;scope:string;createdAt:string;attempted:boolean;status:'queued'|'conflict';error?:string;reasons?:string[];
 /** The server stores the result under this ID, so sending the same entry again never records it twice. */
 id:string;
 /** Stays the same when a conflicting entry is applied again under a new operation ID. */
 ref:string;
 /** The person's own words or the recipe title, shown untranslated. */
 label:string;
 /** Records this entry reads or changes. An unresolved entry holds back later ones that share a record. */
 touches:string[];
}&(
 |{kind:'manual_item';body:{label:string;quantity:string;unit:string;category:string};checked:boolean}
 |{kind:'vote';round:string;recipe:string;choice:Choice|null;/** Own choices this device already knew about. */known:(Choice|null)[]}
 |{kind:'cooked';plan:string;body:CookedBody}
 |{kind:'eaten';plan:string;event:string;body:EatenBody}
 |{kind:'outcome';plan:string;event:string;body:OutcomeBody}
);
type Without<T>=Omit<T,'client_operation_id'>;
export type CookedBody=Without<components['schemas']['BatchBody']>&{production_id:string};
export type EatenBody=Without<components['schemas']['ConsumptionBody']>;
export type OutcomeBody=Without<components['schemas']['OutcomeBody']>;
/** Food that was cooked without a connection has no server ID yet. */
export const localFood=(ref:string)=>'local:'+ref;

/** Entries that may proceed: neither in conflict nor building on one that is. */
export function runnable(actions:Action[]):Action[]{
 const held=new Set<string>();const free:Action[]=[];
 for(const action of actions){
  if(action.status==='conflict'||action.touches.some(key=>held.has(key)))action.touches.forEach(key=>held.add(key));
  else free.push(action);
 }
 return free;
}

export type ActionStore={
 read:()=>Promise<Action[]>;
 /** Applies the change only if the entry still exists; reports whether it did. */
 change:(sequence:number,changes:Partial<Pick<Action,'attempted'|'status'|'error'|'reasons'>>)=>Promise<boolean>;
 complete:(action:Action,result:unknown)=>Promise<void>;
};
const retryLater=(error:ApiError)=>error.status<400||error.status>=500||[401,408,429].includes(error.status)||(error.status===403&&error.code!=='VOTER_REQUIRED');

/** Sends entries one at a time in recorded order. Returns how many the server confirmed. */
export async function replayActions(store:ActionStore,send:(action:Action)=>Promise<unknown>,valid:()=>boolean=()=>true){
 let sent=0;
 while(valid()){
  // Read again after every entry: confirming one can complete the content of the next.
  const action=runnable(await store.read())[0];
  if(!action||!valid()||!await store.change(action.sequence!,{attempted:true}))return sent;
  try{const result=await send(action);if(!valid())return sent;await store.complete(action,result);sent+=1;}
  catch(error){
   if(!valid())return sent;
   // Uncertain outcomes keep the exact entry; repeating it is safe.
   if(!(error instanceof ApiError)||retryLater(error))return sent;
   await store.change(action.sequence!,{status:'conflict',error:error.code,reasons:error.reasons});
  }
 }
 return sent;
}

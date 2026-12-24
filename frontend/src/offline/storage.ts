import type {components} from '../api/schema';
import {randomUUID} from '../uuid';
import {localFood,type Action} from './actions';

export type Me=components['schemas']['MeResult'];
export type Shopping=components['schemas']['ShoppingView'];
export type Summary=components['schemas']['PlanSummary'];
export type Seen={label:string;unit:string;quantity:string;needed:string;checked:boolean};
export type Pending={sequence?:number;scope:string;itemId:string;client_operation_id:string;expected_revision:number;checked:boolean;attempted:boolean;status:'queued'|'conflict';error?:string;serverRevision?:number;
 /** Missing on changes saved by an earlier version. */
 seen?:Seen};
export type Snapshot={scope:string;value:Shopping;plans:Summary[];savedAt:string};
export type Copy={key:string;scope:string;path:string;value:unknown;savedAt:string};
// The name is historical; the schema version below is what upgrades existing devices.
const name='mise-private-v1';
const scoped=['snapshots','queue','responses','actions'] as const;const keptCopies=300;
// Not a possible username: names are trimmed.
const lastUser=' last';
let epoch=0;let allowedScopes=new Set<string>();let activeUser='';
export const scopeKey=(user:string,household:string)=>user+':'+household;
const channel=typeof window!=='undefined'&&typeof window.BroadcastChannel==='function'?new window.BroadcastChannel('kredenz-offline-changes'):null;
if(channel)channel.onmessage=()=>window.dispatchEvent(new Event('kredenz-offline-change'));
export function changed(){window.dispatchEvent(new Event('kredenz-offline-change'));channel?.postMessage(null);}
function open():Promise<IDBDatabase>{return new Promise((resolve,reject)=>{
 const request=indexedDB.open(name,2);
 request.onupgradeneeded=()=>{const db=request.result;
  if(!db.objectStoreNames.contains('session')){db.createObjectStore('session');db.createObjectStore('snapshots',{keyPath:'scope'});db.createObjectStore('queue',{keyPath:'sequence',autoIncrement:true}).createIndex('scope','scope');}
  if(!db.objectStoreNames.contains('responses')){const copies=db.createObjectStore('responses',{keyPath:'key'});copies.createIndex('scope','scope');copies.createIndex('age',['scope','savedAt']);db.createObjectStore('actions',{keyPath:'sequence',autoIncrement:true}).createIndex('scope','scope');}
 };
 request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error);
});}
async function transact<T>(stores:readonly string[],mode:IDBTransactionMode,run:(transaction:IDBTransaction,set:(value:T)=>void)=>void):Promise<T>{
 const expected=epoch;const db=await open();
 if(mode==='readwrite'&&expected!==epoch){db.close();throw new Error('Private storage session changed');}
 return new Promise((resolve,reject)=>{let result:T;const transaction=db.transaction(stores,mode);
 transaction.oncomplete=()=>{db.close();resolve(result);};transaction.onerror=()=>{db.close();reject(transaction.error);};transaction.onabort=()=>{db.close();reject(transaction.error??new Error('Private storage transaction aborted'));};
 try{run(transaction,value=>{result=value;});}catch(error){transaction.abort();reject(error);}
 });
}
export function pending(scope?:string):Promise<Pending[]>{return transact(['queue'],'readonly',(tx,set)=>{
 const store=tx.objectStore('queue');const request=scope?store.index('scope').getAll(scope):store.getAll();request.onsuccess=()=>set(request.result as Pending[]);
});}
function authorize(scope:string){if(!allowedScopes.has(scope))throw new Error('Private storage identity is no longer active');}
/** Bookkeeping without `notify` never triggers another synchronization, so failures wait for the next interval. */
export async function putPending(value:Pending,notify=true){authorize(value.scope);await transact<void>(['queue'],'readwrite',tx=>{tx.objectStore('queue').put(value);});if(notify)changed();}
export async function removePending(sequence:number){await transact<void>(['queue'],'readwrite',tx=>{tx.objectStore('queue').delete(sequence);});changed();}
/**
 * Replaces all waiting changes of an item in one step, or removes them without a replacement.
 * Does nothing and reports false if they changed since they were read, here or in another tab.
 */
export async function replaceItem(scope:string,rows:Pending[],replacement?:Pending){
 if(replacement)authorize(scope);const read=rows.map(row=>row.sequence).join();
 const done=await transact<boolean>(['queue'],'readwrite',(tx,set)=>{const store=tx.objectStore('queue');const request=store.index('scope').getAll(scope);
  request.onsuccess=()=>{const current=(request.result as Pending[]).filter(row=>row.itemId===rows[0].itemId);
   if(current.map(row=>row.sequence).join()!==read){set(false);return;}
   for(const row of current)store.delete(row.sequence!);if(replacement)store.put(replacement);set(true);};
 });
 if(done)changed();return done;
}
export function snapshot(scope:string):Promise<Snapshot|undefined>{return transact(['snapshots'],'readonly',(tx,set)=>{const request=tx.objectStore('snapshots').get(scope);request.onsuccess=()=>set(request.result);});}
export async function saveSnapshot(value:Snapshot){authorize(value.scope);await transact<void>(['snapshots'],'readwrite',tx=>{tx.objectStore('snapshots').put(value);});}
export async function rememberedSession(login:string|null):Promise<Me|undefined>{const expected=epoch;const me=await transact<Me|undefined>(['session'],'readonly',(tx,set)=>{const request=tx.objectStore('session').get(login??lastUser);request.onsuccess=()=>set(request.result);});if(me&&expected===epoch){activeUser=me.user_id;allowedScopes=new Set(me.households.map(h=>scopeKey(me.user_id,h.id)));}return expected===epoch?me:undefined;}
export async function rememberSession(me:Me){
 // No cookie, CSRF token or server session token is persisted here.
 const allowed=new Set(me.households.map(h=>scopeKey(me.user_id,h.id)));allowedScopes=allowed;activeUser=me.user_id;
 await transact<void>(['session',...scoped],'readwrite',tx=>{
  for(const key of [lastUser,me.login])tx.objectStore('session').put({...me,csrf_token:''},key);
  // Other users of this browser keep their unsent changes; only this user's former households are dropped.
  // Key cursors keep this periodic check cheap: saved values are never loaded.
  for(const name of scoped){const store=tx.objectStore(name);const request=name==='snapshots'?store.openKeyCursor():store.index('scope').openKeyCursor();
   request.onsuccess=()=>{const cursor=request.result;if(cursor){const scope=String(cursor.key);if(scope.startsWith(me.user_id+':')&&!allowed.has(scope))store.delete(cursor.primaryKey);cursor.continue();}};}
 });changed();
}
export async function clearScope(scope:string){allowedScopes.delete(scope);epoch++;await transact<void>(scoped,'readwrite',tx=>{
 tx.objectStore('snapshots').delete(scope);
 for(const name of ['queue','responses','actions']){const store=tx.objectStore(name);const request=store.index('scope').openKeyCursor(scope);request.onsuccess=()=>{const cursor=request.result;if(cursor){store.delete(cursor.primaryKey);cursor.continue();}};}
});changed();}

/** The current user's scope for a household, or null when nothing private may be stored for it. */
export function activeScope(household:string){const scope=scopeKey(activeUser,household);return allowedScopes.has(scope)?scope:null;}
export function hasCopy(scope:string,path:string){return transact<boolean>(['responses'],'readonly',(tx,set)=>{const request=tx.objectStore('responses').getKey(scope+'|'+path);request.onsuccess=()=>set(request.result!==undefined);});}
export function readCopy(scope:string,path:string){return transact<Copy|undefined>(['responses'],'readonly',(tx,set)=>{const request=tx.objectStore('responses').get(scope+'|'+path);request.onsuccess=()=>set(request.result);});}
export async function saveCopy(scope:string,path:string,value:unknown){authorize(scope);await transact<void>(['responses'],'readwrite',tx=>{tx.objectStore('responses').put({key:scope+'|'+path,scope,path,value,savedAt:new Date().toISOString()} satisfies Copy);});}
/** Forgets the oldest copies so the storage on a phone stays bounded. */
export function trimCopies(scope:string){return transact<void>(['responses'],'readwrite',tx=>{
 const store=tx.objectStore('responses');const count=store.index('scope').count(scope);
 count.onsuccess=()=>{let surplus=count.result-keptCopies;if(surplus<=0)return;const request=store.index('age').openKeyCursor(IDBKeyRange.bound([scope],[scope,[]]));
  request.onsuccess=()=>{const cursor=request.result;if(cursor&&surplus-->0){store.delete(cursor.primaryKey);cursor.continue();}};};
});}

export function actions(scope?:string):Promise<Action[]>{return transact(['actions'],'readonly',(tx,set)=>{const store=tx.objectStore('actions');const request=scope?store.index('scope').getAll(scope):store.getAll();request.onsuccess=()=>set(request.result as Action[]);});}
/** Adds an entry, replacing earlier ones it supersedes in the same step. */
export async function addAction(action:Action,superseded:number[]=[]){authorize(action.scope);await transact<void>(['actions'],'readwrite',tx=>{const store=tx.objectStore('actions');for(const sequence of superseded)store.delete(sequence);store.add(action);});changed();}
export async function changeAction(sequence:number,changes:Record<string,unknown>,notify=true){
 const found=await transact<boolean>(['actions'],'readwrite',(tx,set)=>{const store=tx.objectStore('actions');const request=store.get(sequence);request.onsuccess=()=>{set(!!request.result);if(request.result)store.put({...request.result,...changes,sequence});};});
 if(notify)changed();return found;
}
/** Discards entries together with everything that builds on food they would have created. */
export async function discardAction(action:Action){await transact<void>(['actions'],'readwrite',tx=>{const store=tx.objectStore('actions');store.delete(action.sequence!);
 const request=store.index('scope').getAll(action.scope);request.onsuccess=()=>{for(const row of request.result as Action[])if(action.kind==='cooked'&&row.touches.includes('food:'+localFood(action.ref)))store.delete(row.sequence!);};
});changed();}
/** Removes a confirmed entry and hands its server IDs to the entries that waited for them. */
export async function completeAction(action:Action,result:unknown){
 await transact<void>(['actions','queue'],'readwrite',tx=>{const store=tx.objectStore('actions');
  if(action.kind==='manual_item'){const item=result as components['schemas']['ShoppingItemView'];const request=store.get(action.sequence!);
   // The checkbox may have changed while the item was being sent, so read the current entry.
   request.onsuccess=()=>{if(request.result?.checked)tx.objectStore('queue').put({scope:action.scope,itemId:item.id,client_operation_id:randomUUID(),expected_revision:item.revision,checked:true,attempted:false,status:'queued'} satisfies Pending);store.delete(action.sequence!);};return;}
  store.delete(action.sequence!);
  if(action.kind!=='cooked')return;
  const food=(result as components['schemas']['BatchView']).food_id;if(!food)return;const local=localFood(action.ref);
  const request=store.index('scope').getAll(action.scope);request.onsuccess=()=>{for(const row of request.result as Action[])if(row.kind==='eaten'&&row.body.food_id===local)
   store.put({...row,body:{...row.body,food_id:food},touches:row.touches.map(key=>key==='food:'+local?'food:'+food:key)});};
 });changed();
}

import type {components} from '../api/schema';

export type Me=components['schemas']['MeResult'];
export type Shopping=components['schemas']['ShoppingView'];
export type Summary=components['schemas']['PlanSummary'];
export type Seen={label:string;unit:string;quantity:string;needed:string;checked:boolean};
export type Pending={sequence?:number;scope:string;itemId:string;client_operation_id:string;expected_revision:number;checked:boolean;attempted:boolean;status:'queued'|'conflict';error?:string;serverRevision?:number;
 /** Missing on changes saved by an earlier version. */
 seen?:Seen};
export type Snapshot={scope:string;value:Shopping;plans:Summary[];savedAt:string};
const name='mise-private-v1';
// Not a possible username: names are trimmed.
const lastUser=' last';
let epoch=0;let allowedScopes=new Set<string>();
export const scopeKey=(user:string,household:string)=>user+':'+household;
const channel=typeof window!=='undefined'&&typeof window.BroadcastChannel==='function'?new window.BroadcastChannel('kredenz-offline-changes'):null;
if(channel)channel.onmessage=()=>window.dispatchEvent(new Event('kredenz-offline-change'));
export function changed(){window.dispatchEvent(new Event('kredenz-offline-change'));channel?.postMessage(null);}
function open():Promise<IDBDatabase>{return new Promise((resolve,reject)=>{
 const request=indexedDB.open(name,1);
 request.onupgradeneeded=()=>{const db=request.result;db.createObjectStore('session');db.createObjectStore('snapshots',{keyPath:'scope'});const queue=db.createObjectStore('queue',{keyPath:'sequence',autoIncrement:true});queue.createIndex('scope','scope');};
 request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error);
});}
async function transact<T>(stores:string[],mode:IDBTransactionMode,run:(transaction:IDBTransaction,set:(value:T)=>void)=>void):Promise<T>{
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
export async function rememberedSession(login:string|null):Promise<Me|undefined>{const expected=epoch;const me=await transact<Me|undefined>(['session'],'readonly',(tx,set)=>{const request=tx.objectStore('session').get(login??lastUser);request.onsuccess=()=>set(request.result);});if(me&&expected===epoch)allowedScopes=new Set(me.households.map(h=>scopeKey(me.user_id,h.id)));return expected===epoch?me:undefined;}
export async function rememberSession(me:Me){
 // No cookie, CSRF token or server session token is persisted here.
 const allowed=new Set(me.households.map(h=>scopeKey(me.user_id,h.id)));allowedScopes=allowed;
 await transact<void>(['session','snapshots','queue'],'readwrite',tx=>{
  for(const key of [lastUser,me.login])tx.objectStore('session').put({...me,csrf_token:''},key);
  // Other users of this browser keep their unsent changes; only this user's former households are dropped.
  for(const name of ['snapshots','queue']){const request=tx.objectStore(name).openCursor();request.onsuccess=()=>{const cursor=request.result;if(cursor){if(cursor.value.scope.startsWith(me.user_id+':')&&!allowed.has(cursor.value.scope))cursor.delete();cursor.continue();}};}
 });changed();
}
export async function clearScope(scope:string){allowedScopes.delete(scope);epoch++;await transact<void>(['snapshots','queue'],'readwrite',tx=>{
 tx.objectStore('snapshots').delete(scope);const request=tx.objectStore('queue').index('scope').openCursor(scope);request.onsuccess=()=>{const cursor=request.result;if(cursor){cursor.delete();cursor.continue();}};
});changed();}

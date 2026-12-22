import {useEffect,useRef,useState} from 'react';
import type {components} from '../api/schema';
import {ApiError,apiRequest} from '../api/client';
import {useSession} from '../features/account/SessionContext';
import {replay} from './replay';
import {clearScope,pending,putPending,removeItem,removePending,saveSnapshot,snapshot,scopeKey,type Me,type Pending,type Shopping,type Snapshot,type Summary} from './storage';
import {randomUUID} from '../uuid';

type Item=components['schemas']['ShoppingItemView'];
export function useShoppingSync(server:Shopping|null,plans:Summary[]|null,onRefresh:()=>void){
 const {me,selected,clear,refresh}=useSession();const scope=scopeKey(me!.user_id,selected);
 const [drafts,setDrafts]=useState<Map<string,boolean>>(new Map());
 const [cache,setCache]=useState<Snapshot>();const [rows,setRows]=useState<Pending[]>([]);const [error,setError]=useState<unknown>(null);
 const [connection,setConnection]=useState<'offline'|'connecting'|'online'|'syncing'>(navigator.onLine?'connecting':'offline');
 const current=useRef({onRefresh,me,selected});current.current={onRefresh,me,selected};
 const run=useRef<()=>Promise<void>>(async()=>{});const writing=useRef(new Set<string>());
 useEffect(()=>{
  let active=true,busy=false,rerun=false,authLost=false;let socket:WebSocket|null=null;
  const valid=()=>active&&!authLost;
  const storageError=()=>{if(active)setError(new ApiError(0,'LOCAL_STORAGE_FAILED'));};
  const load=async()=>{try{const values=await pending(scope);if(active)setRows(values);}catch{storageError();}};
  void snapshot(scope).then(value=>{if(active)setCache(value);},storageError);void load();
  async function connect(){
   if(!valid())return;if(busy){rerun=true;return;}
   if(!navigator.onLine){setConnection('offline');return;}
   busy=true;setConnection('syncing');
   try{
    const identity=await apiRequest<Me>('/me');
    if(!valid())return;
    if(identity.user_id!==current.current.me!.user_id){authLost=true;void refresh().catch(()=>{});return;}
    if(!identity.households.some(h=>h.id===selected)){authLost=true;await clearScope(scope);void refresh();return;}
    const transmit=()=>replay({read:()=>pending(scope),put:putPending,remove:removePending},async row=>{
     try{return await apiRequest<Item>(`/households/${selected}/shopping-items/${row.itemId}`,{method:'PATCH',body:JSON.stringify({client_operation_id:row.client_operation_id,expected_revision:row.expected_revision,checked:row.checked})},identity.csrf_token);}
     catch(reason){if(reason instanceof ApiError&&reason.status===401){authLost=true;clear();}if(reason instanceof ApiError&&[403,404].includes(reason.status))void refresh().catch(()=>{});throw reason;}
    },valid);
    if(navigator.locks)await navigator.locks.request('kredenz-shopping:'+scope,{ifAvailable:true},async lock=>{if(lock&&valid())await transmit();});else await transmit();
    if(!valid())return;
    await load();setConnection('online');setError(null);current.current.onRefresh();
    if(!socket){
     const opened=new WebSocket(`${location.protocol==='https:'?'wss:':'ws:'}//${location.host}/api/v1/households/${selected}/shopping/notifications`);socket=opened;
     opened.onmessage=event=>{if(!valid())return;try{const value=JSON.parse(event.data);if(value.type==='shopping.changed'&&Number.isInteger(value.revision))current.current.onRefresh();}catch{/* Ignore malformed notifications; HTTP remains authoritative. */}};
     opened.onclose=event=>{if(socket===opened)socket=null;if(!valid())return;
      if(event.code===4401){authLost=true;clear();}
      else if(event.code===4404){authLost=true;void clearScope(scope).then(()=>refresh()).catch(()=>{});}
     };
     opened.onerror=()=>{/* Retry with identity revalidation at the next interval. */};
    }
   }catch(reason){if(!valid())return;if(reason instanceof ApiError&&reason.status===401){authLost=true;clear();}else{setConnection(reason instanceof ApiError&&reason.status===0?'offline':'connecting');setError(reason);}}
   finally{busy=false;if(rerun&&valid()){rerun=false;void connect();}}
  }
  run.current=connect;
  const changed=()=>{void load();void connect();};const offline=()=>{setConnection('offline');socket?.close();socket=null;};
  window.addEventListener('kredenz-offline-change',changed);window.addEventListener('online',connect);window.addEventListener('offline',offline);window.addEventListener('focus',connect);
  const timer=window.setInterval(connect,10_000);void connect();
  return()=>{active=false;socket?.close();window.clearInterval(timer);window.removeEventListener('kredenz-offline-change',changed);window.removeEventListener('online',connect);window.removeEventListener('offline',offline);window.removeEventListener('focus',connect);};
 },[scope]);
 useEffect(()=>{
  if(!server?.list_id||!plans)return;
  const value={scope,value:server,plans,savedAt:new Date().toISOString()};setCache(value);
  void saveSnapshot(value).catch(()=>setError(new ApiError(0,'LOCAL_STORAGE_FAILED')));
 },[server,plans,scope]);
 async function enqueue(item:Item,checked:boolean){
  if(writing.current.has(item.id))return;writing.current.add(item.id);setDrafts(previous=>new Map(previous).set(item.id,checked));
  try{
   const existing=(await pending(scope)).filter(row=>row.itemId===item.id);const last=existing.at(-1);
   if(last?.checked===checked)return;
   await putPending({scope,itemId:item.id,client_operation_id:randomUUID(),expected_revision:last?last.expected_revision+1:item.revision,checked,attempted:false,status:'queued'});
   setRows(await pending(scope));void run.current();
  }catch{setError(new ApiError(0,'LOCAL_STORAGE_FAILED'));}
  finally{writing.current.delete(item.id);setDrafts(previous=>{const next=new Map(previous);next.delete(item.id);return next;});}
 }
 async function resolve(itemId:string,keepLocal:boolean,currentItem?:Item){
  try{const values=(await pending(scope)).filter(row=>row.itemId===itemId);const desired=values.at(-1)?.checked;
   await removeItem(scope,itemId);if(keepLocal&&currentItem&&desired!==undefined)await enqueue(currentItem,desired);else{setRows(await pending(scope));current.current.onRefresh();}
  }catch{setError(new ApiError(0,'LOCAL_STORAGE_FAILED'));}
 }
 const pendingByItem=new Map<string,Pending>();for(const row of rows)pendingByItem.set(row.itemId,row);
 const choices=new Map<string,boolean>();for(const row of rows)choices.set(row.itemId,row.checked);for(const [id,choice] of drafts)choices.set(id,choice);
 const conflicts=new Map<string,Pending>();for(const row of rows)if(row.status==='conflict')conflicts.set(row.itemId,row);
 return {cache,rows,pendingByItem,choices,conflicts,connection,error,enqueue,resolve,retry:()=>void run.current()};
}

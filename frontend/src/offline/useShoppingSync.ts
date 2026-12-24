import {useEffect,useRef,useState} from 'react';
import type {components} from '../api/schema';
import {ApiError,apiRequest} from '../api/client';
import {useSession} from '../features/account/SessionContext';
import {replay} from './replay';
import {replayActions} from './actions';
import {getReach,readAgain,subscribe} from './connection';
import {prepareOffline} from './prepare';
import {sendAction} from './send';
import {decide,seenItem,withAnswers} from './settle';
import {actions,changeAction,completeAction,clearScope,pending,putPending,removePending,replaceItem,saveSnapshot,snapshot,scopeKey,type Me,type Pending,type Shopping,type Snapshot,type Summary} from './storage';
import {randomUUID} from '../uuid';

type Item=components['schemas']['ShoppingItemView'];
export function useShoppingSync(server:Shopping|null,plans:Summary[]|null,onRefresh:()=>void){
 const {me,selected,clear,refresh}=useSession();const scope=scopeKey(me!.user_id,selected);
 const [drafts,setDrafts]=useState<Map<string,boolean>>(new Map());
 const [cache,setCache]=useState<Snapshot>();const [rows,setRows]=useState<Pending[]>([]);const [error,setError]=useState<unknown>(null);
 const [connection,setConnection]=useState<'offline'|'connecting'|'online'|'syncing'>(getReach()==='offline'?'offline':'connecting');
 const current=useRef({onRefresh,me,selected});current.current={onRefresh,me,selected};
 const run=useRef<(asked?:boolean)=>Promise<void>>(async()=>{});const writing=useRef(new Map<string,Promise<void>>());
 // Answers to own changes, shown until the shared list has caught up. The ref serves taps that follow at once.
 const [answers,setAnswers]=useState<ReadonlyMap<string,Item>>(new Map());const latest=useRef(answers);
 const answered=(item:Item)=>{if((latest.current.get(item.id)?.revision??0)>=item.revision)return;latest.current=new Map(latest.current).set(item.id,item);setAnswers(latest.current);};
 const waiting=useRef(0);waiting.current=rows.length;
 useEffect(()=>{
  let active=true,busy=false,rerun=false,authLost=false;let socket:WebSocket|null=null;
  const valid=()=>active&&!authLost;
  // Entries made just now need their results on this device too; otherwise ten minutes is recent enough.
  let prepared=0;let preparing:number|undefined;const controller=new AbortController();
  const prepare=()=>{if(preparing)return;preparing=window.setTimeout(()=>{
   prepared=Date.now();preparing=undefined;const household=current.current.me?.households.find(value=>value.id===selected);
   if(valid()&&household&&getReach()==='online')void prepareOffline(selected,household.timezone,controller.signal).catch(()=>{prepared=0;});
  },4_000);};
  const storageError=()=>{if(active)setError(new ApiError(0,'LOCAL_STORAGE_FAILED'));};
  const load=async()=>{try{const values=await pending(scope);if(active)setRows(values);}catch{storageError();}};
  void snapshot(scope).then(value=>{if(active)setCache(value);},storageError);void load();
  // The regular refresh stays silent. Only a request by hand or a slow transfer is worth a changing label.
  async function connect(asked?:unknown){
   if(!valid())return;if(asked===true&&navigator.onLine&&getReach()!=='offline')setConnection('syncing');if(busy){rerun=true;return;}
   if(!navigator.onLine){setConnection('offline');return;}
   busy=true;const slow=window.setTimeout(()=>{if(valid()&&waiting.current&&getReach()!=='offline')setConnection('syncing');},4_000);
   try{
    const identity=await apiRequest<Me>('/me',{},undefined,{wait:8_000});
    if(!valid())return;
    if(identity.user_id!==current.current.me!.user_id){authLost=true;void refresh().catch(()=>{});return;}
    if(!identity.households.some(h=>h.id===selected)){authLost=true;await clearScope(scope);void refresh();return;}
    let sent=0;const store={read:()=>actions(scope),change:(sequence:number,changes:Record<string,unknown>)=>changeAction(sequence,changes,changes.status==='conflict'),complete:completeAction};
    const transmit=async()=>{
     // Added items first: a tick on one of them becomes an ordinary shopping change.
     sent=await replayActions(store,async action=>{try{return await sendAction(`/households/${selected}`,action,identity.csrf_token);}catch(reason){if(reason instanceof ApiError&&reason.status===401){authLost=true;clear();}throw reason;}},valid);
     await replay({read:()=>pending(scope),put:row=>putPending(row,row.status==='conflict'),remove:removePending},async row=>{
     try{const result=await apiRequest<Item>(`/households/${selected}/shopping-items/${row.itemId}`,{method:'PATCH',body:JSON.stringify({client_operation_id:row.client_operation_id,expected_revision:row.expected_revision,checked:row.checked})},identity.csrf_token,{wait:15_000});if(valid())answered(result);return result;}
     catch(reason){if(reason instanceof ApiError&&reason.status===401){authLost=true;clear();}if(reason instanceof ApiError&&[403,404].includes(reason.status))void refresh().catch(()=>{});throw reason;}
     },valid);
    };
    if(navigator.locks)await navigator.locks.request('kredenz-shopping:'+scope,{ifAvailable:true},async lock=>{if(lock&&valid())await transmit();});else await transmit();
    if(!valid())return;
    await load();if(getReach()==='offline'){setConnection('offline');return;}
    setConnection('online');setError(null);if(sent)readAgain();current.current.onRefresh();
    if(sent||Date.now()-prepared>600_000)prepare();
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
   finally{window.clearTimeout(slow);busy=false;if(rerun&&valid()){rerun=false;void connect();}}
  }
  run.current=connect;
  const changed=()=>{void load();void connect();};const offline=()=>{setConnection('offline');const open=socket;socket=null;open?.close();};
  window.addEventListener('kredenz-offline-change',changed);window.addEventListener('online',connect);window.addEventListener('offline',offline);window.addEventListener('focus',connect);
  // Data saved on another screen, for example a confirmed week, belongs in the copy as well.
  window.addEventListener('kredenz-data-saved',prepare);const unsubscribe=subscribe(()=>{if(getReach()==='offline')offline();});
  const timer=window.setInterval(connect,10_000);void connect();
  return()=>{active=false;controller.abort();window.clearTimeout(preparing);window.removeEventListener('kredenz-data-saved',prepare);unsubscribe();socket?.close();window.clearInterval(timer);window.removeEventListener('kredenz-offline-change',changed);window.removeEventListener('online',connect);window.removeEventListener('offline',offline);window.removeEventListener('focus',connect);};
 },[scope]);
 useEffect(()=>{
  if(!server?.list_id||!plans)return;
  const value={scope,value:withAnswers(server,answers),plans,savedAt:new Date().toISOString()};setCache(value);
  void saveSnapshot(value).catch(()=>setError(new ApiError(0,'LOCAL_STORAGE_FAILED')));
 },[server,plans,scope,answers]);
 const change=(item:Item,checked:boolean,before=item.checked,revision=item.revision):Pending=>({scope,itemId:item.id,client_operation_id:randomUUID(),expected_revision:revision,checked,attempted:false,status:'queued',seen:seenItem(item,before)});
 // Each newly loaded list settles rejected choices that need no decision. Running only then, and
 // not when the queue changes, keeps an outdated list from sending the same choice in circles.
 useEffect(()=>{
  if(!server)return;const list=server;
  void (async()=>{
   const items=new Map(list.sections.flatMap(section=>section.items).map(item=>[item.id,item]));const groups=new Map<string,Pending[]>();for(const row of await pending(scope))groups.set(row.itemId,[...groups.get(row.itemId)??[],row]);
   for(const [id,group] of groups){
    if(group[0].status!=='conflict')continue;const item=items.get(id);const decision=decide(group,item,list.stale);
    if(decision==='drop')await replaceItem(scope,group);
    else if(decision==='resend')await replaceItem(scope,group,change(item!,group.at(-1)!.checked));
   }
  })().catch(()=>setError(new ApiError(0,'LOCAL_STORAGE_FAILED')));
 },[server,scope]);
 /** Taps on one item are saved in order, so a quick second tap counts instead of being ignored. */
 function enqueue(item:Item,checked:boolean){
  setDrafts(previous=>new Map(previous).set(item.id,checked));
  const saved=(writing.current.get(item.id)??Promise.resolve()).then(async()=>{
   try{
    const last=(await pending(scope)).filter(row=>row.itemId===item.id).at(-1);const answer=latest.current.get(item.id);const base=answer&&answer.revision>item.revision?answer:item;
    if((last??base).checked===checked)return;
    await putPending(change(base,checked,(last??base).checked,last?last.expected_revision+1:base.revision));
    setRows(await pending(scope));void run.current();
   }catch{setError(new ApiError(0,'LOCAL_STORAGE_FAILED'));}
   finally{if(writing.current.get(item.id)===saved){writing.current.delete(item.id);setDrafts(previous=>{const next=new Map(previous);next.delete(item.id);return next;});}}
  });
  writing.current.set(item.id,saved);
 }
 async function resolve(itemId:string,keepLocal:boolean,currentItem?:Item){
  try{const values=(await pending(scope)).filter(row=>row.itemId===itemId);const desired=values.at(-1)?.checked;
   if(desired!==undefined)await replaceItem(scope,values,keepLocal&&currentItem&&currentItem.checked!==desired?change(currentItem,desired):undefined);
   setRows(await pending(scope));if(keepLocal)void run.current();else current.current.onRefresh();
  }catch{setError(new ApiError(0,'LOCAL_STORAGE_FAILED'));}
 }
 const pendingByItem=new Map<string,Pending>();for(const row of rows)pendingByItem.set(row.itemId,row);
 const choices=new Map<string,boolean>();for(const row of rows)choices.set(row.itemId,row.checked);for(const [id,choice] of drafts)choices.set(id,choice);
 const conflicts=new Map<string,Pending>();for(const row of rows)if(row.status==='conflict')conflicts.set(row.itemId,row);
 return {cache,rows,pendingByItem,choices,conflicts,connection,error,enqueue,resolve,answers,retry:()=>void run.current(true)};
}

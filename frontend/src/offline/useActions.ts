import {useEffect,useRef,useState} from 'react';
import {ApiError,apiRequest} from '../api/client';
import {useSession} from '../features/account/SessionContext';
import {randomUUID} from '../uuid';
import type {Action} from './actions';
import {getReach} from './connection';
import {requestFor,sendWait} from './send';
import {actions,activeScope,addAction,scopeKey} from './storage';

type DistributiveOmit<T,K extends PropertyKey>=T extends unknown?Omit<T,K>:never;
export type Entry=DistributiveOmit<Action,'sequence'|'scope'|'createdAt'|'attempted'|'status'|'error'|'reasons'|'ref'>;
const storageError=()=>new ApiError(0,'LOCAL_STORAGE_FAILED');
export function newAction(scope:string,entry:Entry,attempted=false):Action{return {...entry,ref:entry.id,scope,createdAt:new Date().toISOString(),attempted,status:'queued'} as Action;}
export async function queue(scope:string,entry:Entry,attempted=false,superseded:number[]=[]){
 try{await addAction(newAction(scope,entry,attempted),superseded);}catch{throw storageError();}
}

export function useActions(){
 const {me,selected}=useSession();const scope=scopeKey(me!.user_id,selected);const [rows,setRows]=useState<Action[]>([]);
 useEffect(()=>{
  let active=true;const load=()=>{void actions(scope).then(values=>{if(active)setRows(previous=>previous.length||values.length?values:previous);},()=>{});};
  load();window.addEventListener('kredenz-offline-change',load);return()=>{active=false;window.removeEventListener('kredenz-offline-change',load);};
 },[scope]);
 /**
  * Records an entry directly while connected, so its problems appear where it was entered.
  * Without a certain answer it is saved here and sent later under the same operation ID.
  */
 async function record(entry:Entry){
  const waiting=await actions(scope).catch(()=>[] as Action[]);let attempted=false;
  if(getReach()!=='offline'&&!waiting.length){
   const {path,...options}=requestFor(newAction(scope,entry));attempted=true;
   try{await apiRequest(`/households/${selected}`+path,options,me!.csrf_token,{wait:sendWait});return;}
   catch(error){if(!(error instanceof ApiError&&error.status===0)||activeScope(selected)!==scope)throw error;}
  }
  await queue(scope,entry,attempted);
 }
 return {rows,scope,record};
}

/** Keeps entries that were just sent until `data` was read again, so nothing jumps back for a moment. */
export function useUntilRead(rows:Action[],data:unknown):Action[]{
 const held=useRef({data,rows});
 const sent=held.current.data===data?held.current.rows.filter(row=>row.status!=='conflict'&&!rows.some(value=>value.id===row.id)):[];
 held.current={data,rows:sent.length?[...sent,...rows].sort((a,b)=>a.sequence!-b.sequence!):rows};
 return held.current.rows;
}

/** An unchanged form keeps its operation ID, so saving again after a lost response never records it twice. */
export function useOperationId(){
 const last=useRef({content:'',id:''});
 return (body:object)=>{const content=JSON.stringify(body);if(last.current.content!==content)last.current={content,id:randomUUID()};return last.current.id;};
}

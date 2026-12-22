import {ApiError} from '../api/client';
import type {Pending} from './storage';

export type ReplayStore={read:()=>Promise<Pending[]>;put:(row:Pending)=>Promise<void>;remove:(sequence:number)=>Promise<void>};
export async function replay(store:ReplayStore,send:(row:Pending)=>Promise<{revision:number}>,valid:()=>boolean=()=>true){
 const groups=new Map<string,Pending[]>();
 for(const row of await store.read()){const group=groups.get(row.itemId)??[];group.push(row);groups.set(row.itemId,group);}
 await Promise.all([...groups.values()].map(async rows=>{
  let previousRevision:number|undefined;
  for(const original of rows){
   if(!valid()||original.status==='conflict')break;
   const row={...original,expected_revision:!original.attempted&&previousRevision!==undefined?previousRevision:original.expected_revision,attempted:true};
   await store.put(row);
   try{const result=await send(row);if(!valid())return;await store.remove(row.sequence!);previousRevision=result.revision;}
   catch(error){
    if(!valid())return;
    if(error instanceof ApiError&&error.status>=400&&error.status<500&&![401,403,404,429].includes(error.status))await store.put({...row,status:'conflict',error:error.code,serverRevision:typeof error.params.current_revision==='number'?error.params.current_revision:undefined});
    else if(error instanceof ApiError&&error.status===404)await store.put({...row,status:'conflict',error:'SHOPPING_ITEM_REMOVED'});
    // Network/server failures retain the exact attempted request for safe retry.
    break;
   }
  }
 }));
}

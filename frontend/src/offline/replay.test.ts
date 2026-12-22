import {describe,expect,it} from 'vitest';
import {ApiError} from '../api/client';
import {replay,type ReplayStore} from './replay';
import type {Pending} from './storage';
function memory(rows:Pending[]){let current=structuredClone(rows);const store:ReplayStore={read:async()=>structuredClone(current),put:async row=>{current=current.map(value=>value.sequence===row.sequence?structuredClone(row):value);},remove:async id=>{current=current.filter(value=>value.sequence!==id);}};return store;}
const operation=(sequence:number,itemId='a',checked=true):Pending=>({sequence,scope:'user:household',itemId,client_operation_id:'operation-'+sequence,expected_revision:1,checked,attempted:false,status:'queued'});
describe('offline operation replay',()=>{
 it('serializes each item and rebases only requests that have never been attempted',async()=>{
  const store=memory([operation(1),operation(2,'a',false)]);const received:Pending[]=[];
  await replay(store,async row=>{received.push(row);return {revision:row.expected_revision+1};});
  expect(received.map(row=>row.expected_revision)).toEqual([1,2]);expect(await store.read()).toEqual([]);
 });
 it('retains the exact uncertain request through retry before the successor',async()=>{
  const store=memory([operation(1),operation(2,'a',false)]);let request:Pending|undefined;
  await replay(store,async row=>{request=structuredClone(row);throw new ApiError(0,'NETWORK_ERROR');});
  expect((await store.read())[0].attempted).toBe(true);
  const retried:Pending[]=[];await replay(store,async row=>{retried.push(row);return {revision:8};});
  expect(retried[0]).toEqual(request);expect(retried[1].expected_revision).toBe(8);
 });
 it('holds a conflict and its successors while unrelated items continue',async()=>{
  const store=memory([operation(1),operation(2,'a',false),operation(3,'b')]);const sent:number[]=[];
  await replay(store,async row=>{sent.push(row.sequence!);if(row.itemId==='a')throw new ApiError(409,'REVISION_CONFLICT',{current_revision:7});return {revision:2};});
  expect(sent.sort()).toEqual([1,3]);expect((await store.read()).map(row=>row.status)).toEqual(['conflict','queued']);expect((await store.read())[0].serverRevision).toBe(7);
  await replay(store,async()=>{throw new Error('A conflict must not be replayed automatically');});
 });
 it('does not discard an operation after the active identity changes',async()=>{
  const store=memory([operation(1)]);let active=true;
  await replay(store,async()=>{active=false;return {revision:2};},()=>active);
  expect(await store.read()).toHaveLength(1);
 });
});

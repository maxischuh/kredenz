import {describe,expect,it} from 'vitest';
import cases from '../../../tests/fixtures/shared/settle.json';
import {decide,withAnswers} from './settle';
import type {Pending,Shopping} from './storage';

type Item=Shopping['sections'][number]['items'][number];
const item=(changes:Partial<Item>={})=>({...cases.item,...changes}) as Item;
const rejected=(changes:Partial<Pending>={}):Pending=>({sequence:1,scope:'s',itemId:'a',client_operation_id:'1',expected_revision:1,checked:true,attempted:true,status:'conflict',error:'REVISION_CONFLICT',serverRevision:3,...changes});
const list=(...items:Item[])=>({revision:1,sections:[{id:null,code:'miscellaneous',label:null,items}]} as unknown as Shopping);

describe('answers shown until the list has caught up',()=>{
 it('keeps a sent tick visible over an older list and yields to a newer one',()=>{
  const answers=new Map([['a',item({revision:4,checked:true})]]);
  expect(withAnswers(list(item()),answers).sections[0].items[0].checked).toBe(true);
  const newer=list(item({revision:5}));expect(withAnswers(newer,answers)).toBe(newer);
 });
 it('never brings back an item that left the list',()=>{expect(withAnswers(list(),new Map([['a',item({revision:9})]])).sections[0].items).toEqual([]);});
});

// The iPhone app reads the same cases, so both ask in the same situations.
describe('settling a rejected choice',()=>{
 it.each(cases.cases)('$name',value=>{
  const ticks=value.ticks.map((changes,index)=>{const {server_revision,...rest}={...cases.rejected,...changes};return rejected({...rest,sequence:index+1,serverRevision:server_revision??undefined} as Partial<Pending>);});
  expect(decide(ticks,value.item?item(value.item):undefined,value.stale)).toBe(value.decision);
 });
});

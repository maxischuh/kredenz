import {describe,expect,it} from 'vitest';
import {decide,seenItem,withAnswers} from './settle';
import type {Pending,Shopping} from './storage';

type Item=Shopping['sections'][number]['items'][number];
const item=(changes:Partial<Item>={}):Item=>({id:'a',revision:3,ingredient_id:null,label:'Milk',state:'as_sold',unit:'count',category:'miscellaneous',gross_qty:'2',stock_qty:'0',required_qty:'2',purchase_qty:'2',purchased_qty:'0',outstanding_qty:'2',leftover_qty:'0',packages:null,checked:false,manual:true,production_ids:[],recipe_ids:[],...changes});
const rejected=(changes:Partial<Pending>={}):Pending=>({sequence:1,scope:'s',itemId:'a',client_operation_id:'1',expected_revision:1,checked:true,attempted:true,status:'conflict',error:'REVISION_CONFLICT',serverRevision:3,seen:seenItem(item({revision:1})),...changes});
const list=(...items:Item[])=>({revision:1,sections:[{id:null,code:'miscellaneous',label:null,items}]} as unknown as Shopping);

describe('answers shown until the list has caught up',()=>{
 it('keeps a sent tick visible over an older list and yields to a newer one',()=>{
  const answers=new Map([['a',item({revision:4,checked:true})]]);
  expect(withAnswers(list(item()),answers).sections[0].items[0].checked).toBe(true);
  const newer=list(item({revision:5}));expect(withAnswers(newer,answers)).toBe(newer);
 });
 it('never brings back an item that left the list',()=>{expect(withAnswers(list(),new Map([['a',item({revision:9})]])).sections[0].items).toEqual([]);});
});

describe('settling a rejected choice',()=>{
 it('sends it again when only the revision moved',()=>{expect(decide([rejected()],item(),false)).toBe('resend');});
 it('drops it when the shared state already is what was wanted',()=>{expect(decide([rejected()],item({checked:true,purchase_qty:'5'}),false)).toBe('drop');});
 it('follows the last of several choices',()=>{expect(decide([rejected(),rejected({sequence:2,checked:false,status:'queued'})],item(),false)).toBe('drop');});
 it('waits for a list that includes the rejection',()=>{expect(decide([rejected()],item({revision:2}),false)).toBe('wait');});
 it.each([['amount',{purchase_qty:'3'}],['need behind the same amount',{required_qty:'1'}],['name',{label:'Oat milk'}],['unit',{unit:'ml'}],['need to none',{required_qty:'0'}]] as const)('asks after a changed %s',(_,changes)=>{expect(decide([rejected()],item(changes),false)).toBe('ask');});
 it('asks when another person changed the tick in between',()=>{expect(decide([rejected({checked:true,seen:seenItem(item({checked:true}))})],item(),false)).toBe('ask');});
 it('asks about a removed item, an unknown reason and a change saved by an earlier version',()=>{
  expect(decide([rejected({error:'SHOPPING_ITEM_REMOVED'})],undefined,false)).toBe('ask');
  expect(decide([rejected({error:'OPERATION_ID_REUSED'})],item(),false)).toBe('ask');
  expect(decide([rejected({seen:undefined})],item(),false)).toBe('ask');
 });
 it('holds a calculated item until the list was recalculated',()=>{
  const stale=rejected({error:'SHOPPING_STALE',serverRevision:undefined});
  expect(decide([stale],item({manual:false}),true)).toBe('ask');expect(decide([stale],item({manual:false}),false)).toBe('resend');
 });
});

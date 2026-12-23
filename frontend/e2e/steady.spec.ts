import {test,expect,type Page} from '@playwright/test';
import type {components} from '../src/api/schema';
import {fits,openAs,violations} from './session';
type Item=components['schemas']['ShoppingItemView'];type List=components['schemas']['ShoppingView'];
type Frame={top:number;height:number;checked:boolean;connection:string};
const origin='http://127.0.0.1:4174';

async function login(page:Page,name:string){
 await openAs(page,name,'#library',origin);
 const me=await (await page.request.get(origin+'/api/v1/me')).json();return {root:`${origin}/api/v1/households/${me.households[0].id}`,headers:{origin,'x-csrf-token':me.csrf_token}};
}
/** Records one item in every frame, because a jump of a few frames is what a person notices. */
async function record(page:Page,id:string){await page.evaluate(id=>{
 const frames:unknown[]=[];Object.assign(window,{frames});
 const step=()=>{const row=document.querySelector(`[data-item-id="${id}"]`);if(row){const box=row.getBoundingClientRect();
  frames.push({top:Math.round(box.top+document.querySelector('.app-scroll')!.scrollTop),height:Math.round(box.height),checked:row.querySelector('input')!.checked,connection:document.querySelector('.sync-now')!.textContent});}
  requestAnimationFrame(step);};step();
},id);}
const frames=(page:Page)=>page.evaluate(()=>(window as unknown as {frames:Frame[]}).frames);
const distinct=<T,>(values:T[])=>values.filter((value,index)=>value!==values[index-1]);

test.describe.serial('a shared list on two devices',()=>{
 test.setTimeout(90_000);
 async function start(page:Page,peer:Page,labels:string[]){
  await page.setViewportSize({width:390,height:844});
  const {root,headers}=await login(page,'steady-owner');const other=await login(peer,'steady-peer');
  const plans=await (await page.request.get(root+'/plans')).json();let plan=plans.find((value:{state:string})=>value.state==='confirmed');
  if(!plan){
   const draft=await (await page.request.post(root+'/plans',{headers,data:{week_start:'2027-01-04',meals:[{local_date:'2027-01-04',slot:'dinner',production_key:'external',manual_title:'Synthetische externe Mahlzeit',diners:[{guest_key:'guest',portions:'1'}]}]}})).json();
   plan=await (await page.request.post(root+'/plans/'+draft.id+'/confirm',{headers,data:{expected_revision:draft.revision}})).json();
   expect((await page.request.post(root+'/plans/'+plan.id+'/shopping/recalculate',{headers,data:{expected_revision:plan.revision,expected_list_revision:0}})).status()).toBe(200);
  }
  const items:Item[]=[];for(const label of labels){const response=await page.request.post(root+'/shopping-items/manual',{headers,data:{label,quantity:'2',unit:'count'}});expect(response.status()).toBe(201);items.push(await response.json());}
  const find=async(id:string)=>{const list:List=await (await peer.request.get(root+'/plans/'+plan.id+'/shopping')).json();return list.sections.flatMap(section=>section.items).find(item=>item.id===id)!;};
  const change=async(id:string,quantity:string)=>{const current=await find(id);const response=await peer.request.patch(root+'/shopping-items/'+id+'/manual',{headers:other.headers,data:{expected_revision:current.revision,label:current.label,quantity,unit:'count',category:current.category}});expect(response.status()).toBe(200);};
  await page.getByRole('link',{name:'Einkauf',exact:true}).click();await expect(page.locator(`[data-item-id="${items.at(-1)!.id}"]`)).toBeVisible();
  const row=(id:string)=>page.locator(`[data-item-id="${id}"]`);
  return {items,find,change,row,root,headers,peerHeaders:other.headers};
 }

 test('neither ticking nor the regular refresh moves the list or flips the tick back',async({page,browser})=>{
  const peerContext=await browser.newContext();
  try{
   const {items,row,find}=await start(page,await peerContext.newPage(),['Ruhig A','Ruhig B','Ruhig C']);const [,item]=items;
   await expect(page.locator('.sync-status')).toContainText('Aktuell');
   // Slow answers as on a phone in a shop make every intermediate state visible.
   await page.route(/\/shopping(-items\/.*)?$/,async route=>{await new Promise(resolve=>setTimeout(resolve,400));await route.continue().catch(()=>{});});
   await page.waitForTimeout(1_000);await record(page,item.id);await row(item.id).getByRole('checkbox').click();
   await expect.poll(async()=>(await find(item.id)).checked).toBe(true);
   // Covers one full interval of the background refresh.
   await page.waitForTimeout(12_000);
   const seen=await frames(page);
   expect(distinct(seen.map(frame=>frame.checked))).toEqual([false,true]);
   expect(distinct(seen.map(frame=>frame.top))).toHaveLength(1);expect(distinct(seen.map(frame=>frame.height))).toHaveLength(1);
   expect(distinct(seen.map(frame=>frame.connection)).length).toBeLessThanOrEqual(3);
  }finally{await peerContext.close();}
 });

 test('a change that nobody can see is settled without a question',async({page,context,browser})=>{
  const peerContext=await browser.newContext();
  try{
   const peer=await peerContext.newPage();const {items:[item],row,find,root,peerHeaders}=await start(page,peer,['Still A']);
   await page.evaluate(()=>{Object.assign(window,{asked:0});new MutationObserver(()=>{if(document.querySelector('.sync-conflicts'))Object.assign(window,{asked:1});}).observe(document.body,{childList:true,subtree:true});});
   await context.setOffline(true);await row(item.id).getByRole('checkbox').click();await expect(page.locator('.sync-status')).toContainText('Lokale Änderungen: 1');
   // Someone else ticks and unticks: the revision moved, the item looks the same.
   for(const checked of [true,false])expect((await peer.request.patch(root+'/shopping-items/'+item.id,{headers:peerHeaders,data:{client_operation_id:crypto.randomUUID(),expected_revision:(await find(item.id)).revision,checked}})).status()).toBe(200);
   await context.setOffline(false);await expect.poll(async()=>(await find(item.id)).checked,{timeout:20_000}).toBe(true);
   await expect(page.locator('.sync-status')).not.toContainText('Lokale Änderungen');await expect(row(item.id).getByRole('checkbox')).toBeChecked();
   expect(await page.evaluate(()=>(window as unknown as {asked:number}).asked)).toBe(0);
  }finally{await peerContext.close();}
 });

 test('a changed amount asks at the item and the answer applies to the new amount',async({page,context,browser},info)=>{
  const peerContext=await browser.newContext();
  try{
   const {items:[item],row,find,change}=await start(page,await peerContext.newPage(),['Frage A']);
   await context.setOffline(true);await row(item.id).getByRole('checkbox').click();await change(item.id,'3');await context.setOffline(false);
   const question=row(item.id).getByRole('region',{name:'Änderungen prüfen',exact:true});await expect(question).toContainText('von 2 Stück auf 3 Stück',{timeout:20_000});
   expect((await find(item.id)).checked).toBe(false);await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollTo(0,0));
   await page.getByRole('button',{name:'1 Änderung prüfen',exact:true}).click();await expect(question).toBeInViewport();
   expect(await violations(page)).toEqual([]);
   for(const width of [320,1280]){await page.setViewportSize({width,height:844});expect(await fits(page)).toBe(true);await question.scrollIntoViewIfNeeded();await page.screenshot({path:info.outputPath(`conflict-${width}.png`)});}
   await question.getByRole('button',{name:'Meine Auswahl auf den aktuellen Eintrag anwenden',exact:true}).click();await expect(question).toHaveCount(0);
   await expect.poll(async()=>(await find(item.id)).purchased_qty).toBe('3');await expect(row(item.id).getByRole('checkbox')).toBeChecked();
  }finally{await peerContext.close();}
 });

 test('a removed item is named and a quick second tap counts',async({page,context,browser})=>{
  const peerContext=await browser.newContext();
  try{
   const peer=await peerContext.newPage();const {items:[gone,twice],row,find,root,peerHeaders}=await start(page,peer,['Entfernt A','Doppelt B']);
   await row(twice.id).getByRole('checkbox').evaluate((box:HTMLInputElement)=>{box.click();box.click();});
   await page.waitForTimeout(2_000);expect((await find(twice.id)).checked).toBe(false);await expect(row(twice.id).getByRole('checkbox')).not.toBeChecked();
   await context.setOffline(true);await row(gone.id).getByRole('checkbox').click();await expect(page.locator('.sync-status')).toContainText('Lokale Änderungen: 1');
   expect((await peer.request.delete(root+'/shopping-items/'+gone.id+'/manual?expected_revision='+(await find(gone.id)).revision,{headers:peerHeaders})).status()).toBe(204);
   await context.setOffline(false);const card=page.locator('.sync-conflicts');await expect(card).toContainText('Entfernt A',{timeout:20_000});await expect(card.getByRole('button')).toHaveCount(1);
   await card.getByRole('button').click();await expect(card).toHaveCount(0);await expect(page.locator('.sync-status')).not.toContainText('Änderung');
  }finally{await peerContext.close();}
 });
});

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

 test('nothing around the list moves while the server is slow, failing or out of reach, and the last tick changes no height',async({page,context,browser},info)=>{
  const peerContext=await browser.newContext();
  try{
   const {row,find,root,headers}=await start(page,await peerContext.newPage(),['Fest A','Fest B']);
   const open=async()=>{const plans=await (await page.request.get(root+'/plans')).json();const list:List=await (await page.request.get(root+'/plans/'+plans.find((value:{state:string})=>value.state==='confirmed').id+'/shopping')).json();return list.sections.flatMap(section=>section.items).filter(item=>!item.checked);};
   // The external meal of this household always leaves a note, which would keep the list from being complete.
   const delays={list:0};await page.route('**/plans/*/shopping',async route=>{await new Promise(resolve=>setTimeout(resolve,delays.list));const response=await route.fetch().catch(()=>null);if(!response)return route.abort().catch(()=>{});await route.fulfill({response,json:{...await response.json(),conflicts:[]}}).catch(()=>{});});
   // Everything but one item is bought, so the last tick completes the list.
   const all=await open();for(const item of all.slice(1))expect((await page.request.patch(root+'/shopping-items/'+item.id,{headers,data:{client_operation_id:crypto.randomUUID(),expected_revision:item.revision,checked:true}})).status()).toBe(200);
   const last=all[0];await expect(page.locator('.shopping-item .tick:not(:checked)')).toHaveCount(1);await expect(page.locator('.sync-status')).toContainText('Aktuell');await expect(page.locator('.shopping-conflicts')).toHaveCount(0);
   await page.setViewportSize({width:320,height:640});await page.waitForTimeout(500);
   await page.evaluate(()=>{const layouts:string[]=[],texts:string[]=[],ticks:string[]=[];Object.assign(window,{layouts,texts,ticks});const add=(list:string[],value:string)=>{if(list.at(-1)!==value)list.push(value);};
    const step=()=>{const view=document.querySelector('.shopping-view')!;const top=document.querySelector('.app-scroll')!.scrollTop;
     add(layouts,[...view.querySelectorAll('.sync-status,.list-progress,.list-options,.shopping-section,.shopping-item,.manual-add')].map(element=>{const box=element.getBoundingClientRect();return Math.round(box.top+top)+'/'+Math.round(box.height);}).join(' '));
     add(texts,view.querySelector('.sync-line')!.textContent!);add(ticks,[...view.querySelectorAll<HTMLInputElement>('.tick')].map(box=>(box.checked?1:0)+getComputedStyle(box).outlineStyle).join(' '));requestAnimationFrame(step);};step();});
   const seen=()=>page.evaluate(()=>window as unknown as {layouts:string[];texts:string[];ticks:string[]}).then(()=>page.evaluate(()=>{const {layouts,texts,ticks}=window as unknown as {layouts:string[];texts:string[];ticks:string[]};return {layouts,texts,ticks};}));
   delays.list=700;await page.route('**/shopping-items/*',async route=>{await new Promise(resolve=>setTimeout(resolve,700));await route.continue().catch(()=>{});});
   await row(last.id).getByRole('checkbox').click();await expect.poll(async()=>(await find(last.id)).checked).toBe(true);await page.waitForTimeout(1_500);
   await expect(page.locator('.list-progress')).toContainText('Alles im Korb!');
   // An ordinary tick changes one tick and no text.
   const online=await seen();expect(online.layouts).toHaveLength(1);expect(online.texts).toHaveLength(1);expect(online.ticks).toHaveLength(2);
   await page.route('**/api/v1/**',route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:{code:'DATABASE_UNAVAILABLE'}})}));
   await page.locator('.sync-now').click();await expect(page.locator('.sync-now')).toContainText('Warte auf den Server');await page.unroute('**/api/v1/**');
   await context.setOffline(true);await expect(page.locator('.sync-now')).toContainText('Offline');await expect(page.locator('.sync-line')).toContainText('Stand:');await page.screenshot({path:info.outputPath('offline-320.png')});
   await context.setOffline(false);await expect(page.locator('.sync-now')).toContainText('Aktuell',{timeout:20_000});
   // Only the hint below the list comes and goes, so everything above it stays where it was.
   const rest=await seen();expect([...new Set(rest.layouts.map(layout=>layout.split(' ').slice(0,-1).join(' ')))]).toHaveLength(1);expect(rest.ticks).toHaveLength(2);
  }finally{await peerContext.close();}
 });

 test('a tick shows who bought the item',async({page,browser},info)=>{
  const peerContext=await browser.newContext();
  try{
   const {items:[theirs,mine],row,root,peerHeaders,find}=await start(page,await peerContext.newPage(),['Gekauft A','Gekauft B']);const peer=peerContext.pages()[0];
   const [me,other]=await Promise.all([page,peer].map(async value=>(await value.request.get(origin+'/api/v1/me')).json()));expect(me.avatar.color).not.toBe(other.avatar.color);
   expect((await peer.request.patch(root+'/shopping-items/'+theirs.id,{headers:peerHeaders,data:{client_operation_id:crypto.randomUUID(),expected_revision:(await find(theirs.id)).revision,checked:true}})).status()).toBe(200);
   const tick=row(theirs.id).getByRole('checkbox');await expect(tick).toBeChecked();await expect(tick).toHaveAttribute('data-color',other.avatar.color);await expect(tick).toHaveAttribute('data-initial','S');await expect(tick).toHaveAttribute('title','Gekauft von steady-peer');
   await row(mine.id).getByRole('checkbox').click();await expect(row(mine.id).getByRole('checkbox')).toHaveAttribute('data-color',me.avatar.color);await expect(row(mine.id).getByRole('checkbox')).toHaveAttribute('title','Von dir gekauft');
   for(const colorScheme of ['light','dark'] as const){await page.emulateMedia({colorScheme});expect(await violations(page)).toEqual([]);await row(theirs.id).scrollIntoViewIfNeeded();await page.screenshot({path:info.outputPath(`buyers-${colorScheme}.png`)});}
   // A picture takes the place of the letter; a color in use cannot be chosen twice.
   const picture=await peer.evaluate(async()=>{const canvas=document.createElement('canvas');canvas.width=canvas.height=64;const context=canvas.getContext('2d')!;context.fillStyle='#ffd27a';context.fillRect(0,0,64,64);return canvas.toDataURL('image/png').split(',')[1];});
   expect((await peer.request.put(origin+'/api/v1/me/avatar/picture',{headers:{origin,'x-csrf-token':other.csrf_token,'content-type':'image/png'},data:Buffer.from(picture,'base64')})).status()).toBe(200);
   await page.getByRole('link',{name:'Bibliothek',exact:true}).click();const loaded=page.waitForResponse(response=>/members\/[^/]+\/picture/.test(response.url()));await page.getByRole('link',{name:'Einkauf',exact:true}).click();expect((await loaded).status()).toBe(200);await page.screenshot({path:info.outputPath('buyer-picture.png')});
   await page.locator('.profile-link').click();await expect(page.locator(`.avatar-colors label:has([data-color=${other.avatar.color}]) input`)).toBeDisabled();expect(await violations(page)).toEqual([]);await page.screenshot({path:info.outputPath('taken-color.png')});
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
   await expect(page.locator('.review-changes')).toHaveText('1 Änderung prüfen',{timeout:20_000});await expect(page.locator('.sync-conflicts')).toHaveCount(0);
   const question=row(item.id).getByRole('region',{name:'Änderungen prüfen',exact:true});
   expect((await find(item.id)).checked).toBe(false);await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollTo(0,0));
   await page.getByRole('button',{name:'1 Änderung prüfen',exact:true}).click();await expect(question).toBeInViewport();await expect(question).toContainText('von 2 Stück auf 3 Stück');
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
   await context.setOffline(false);await page.locator('.review-changes').click({timeout:20_000});const card=page.locator('.sync-conflicts');await expect(card).toContainText('Entfernt A',{timeout:20_000});await expect(card.getByRole('button')).toHaveCount(1);
   await card.getByRole('button').click();await expect(card).toHaveCount(0);await expect(page.locator('.sync-status')).not.toContainText('Änderung');
  }finally{await peerContext.close();}
 });
});

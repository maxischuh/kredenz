import {test,expect,type Page} from '@playwright/test';
import type {components} from '../src/api/schema';
import AxeBuilder from '@axe-core/playwright';
import {openAs,setLanguage} from './session';
const origin='http://127.0.0.1:4174';
async function login(page:Page,name:string,english=false,target=origin){
 await openAs(page,name,'#library',target);if(english)await setLanguage(page,'en');
 const me=await (await page.request.get(target+'/api/v1/me')).json();return {root:`/api/v1/households/${me.households[0].id}`,headers:{origin:target,'x-csrf-token':me.csrf_token}};
}
async function privateCounts(page:Page){return page.evaluate(async()=>{
 const db=await new Promise<IDBDatabase>((resolve,reject)=>{const request=indexedDB.open('mise-private-v1');request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error);});
 const counts=await Promise.all(['queue','snapshots','session'].map(name=>new Promise<number>((resolve,reject)=>{const request=db.transaction(name).objectStore(name).count();request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error);})));db.close();return counts;
});}
test('German and English devices converge after offline edits and expose conflicts before switching users',async({browser},info)=>{
 test.setTimeout(120_000);const de=await browser.newContext({locale:'de-DE',viewport:{width:320,height:568}}),en=await browser.newContext({locale:'en-GB',viewport:{width:390,height:844}});
 try{
  const a=await de.newPage(),b=await en.newPage();const {root,headers}=await login(a,'sync-de');const peer=await login(b,'sync-en',true);
  const draftResponse=await a.request.post(origin+root+'/plans',{headers,data:{week_start:'2027-01-04',meals:[{local_date:'2027-01-04',slot:'dinner',production_key:'external',manual_title:'Synthetische externe Mahlzeit',diners:[{guest_key:'synthetic-guest',portions:'1'}]}]}});expect(draftResponse.status()).toBe(201);const draft=await draftResponse.json();const planPath=root+'/plans/'+draft.id;
  const confirmed=await a.request.post(origin+planPath+'/confirm',{headers,data:{expected_revision:draft.revision}});expect(confirmed.status()).toBe(200);
  expect((await a.request.post(origin+planPath+'/shopping/recalculate',{headers,data:{expected_revision:(await confirmed.json()).revision,expected_list_revision:0}})).status()).toBe(200);
  const items:components['schemas']['ShoppingItemView'][]=[];for(const label of ['Synthetischer Eintrag A','Synthetischer Eintrag B','Synthetischer Eintrag C']){const response=await a.request.post(origin+root+'/shopping-items/manual',{headers,data:{label,quantity:'2',unit:'count'}});expect(response.status()).toBe(201);items.push(await response.json());}
  await a.getByRole('link',{name:'Einkauf',exact:true}).click();await b.getByRole('link',{name:'Shopping',exact:true}).click();
  const row=(page:Page,index:number)=>page.locator(`[data-item-id="${items[index].id}"]`),box=(page:Page,index:number)=>row(page,index).getByRole('checkbox');
  const shared=async()=>await (await b.request.get(origin+planPath+'/shopping')).json();
  const find=(value:Awaited<ReturnType<typeof shared>>,index:number)=>value.sections.flatMap((section:{items:{id:string}[]})=>section.items).find((item:{id:string})=>item.id===items[index].id);
  await expect(row(a,0)).toBeVisible();await expect(row(b,0)).toBeVisible();let firstBody:Record<string,unknown>|undefined;
  a.on('request',request=>{if(request.method()==='PATCH'&&request.url().endsWith('/shopping-items/'+items[0].id)&&!firstBody)firstBody=request.postDataJSON();});
  await de.setOffline(true);await box(a,0).check();await expect(a.locator('.sync-status')).toContainText('Lokale Änderungen: 1');
  await box(b,1).check();await expect.poll(async()=>find(await shared(),1).checked).toBe(true);
  await de.setOffline(false);for(const page of [a,b]){await expect(box(page,0)).toBeChecked();await expect(box(page,1)).toBeChecked();}
  await expect(a.locator('.sync-status')).not.toContainText('Lokale Änderungen:');expect(firstBody).toBeDefined();
  const before=await shared();const repeated=await a.request.patch(origin+root+'/shopping-items/'+items[0].id,{headers,data:firstBody});expect(repeated.status()).toBe(200);expect((await repeated.json()).revision).toBe(items[0].revision+1);expect(await shared()).toEqual(before);await expect.poll(async()=>(await privateCounts(a))[0]).toBe(0);
  async function changeQuantity(quantity:string){const current=find(await shared(),0);const response=await b.request.patch(origin+root+'/shopping-items/'+items[0].id+'/manual',{headers:peer.headers,data:{expected_revision:current.revision,label:current.label,quantity,unit:'count',category:'miscellaneous'}});expect(response.status()).toBe(200);}
  // Conflict A does not block the independent pending change to C.
  await de.setOffline(true);await box(a,0).uncheck();await box(a,2).check();await expect(a.locator('.sync-status')).toContainText('Lokale Änderungen: 2');await changeQuantity('1');await de.setOffline(false);
  // The question waits at the item until someone asks for it.
  await expect(row(a,0).getByRole('button',{name:'Änderung prüfen: Synthetischer Eintrag A',exact:true})).toBeVisible();await expect(a.locator('.sync-conflicts')).toHaveCount(0);await a.locator('.review-changes').click();
  await expect(a.getByRole('region',{name:'Änderungen prüfen',exact:true})).toBeVisible();await expect(box(b,0)).toBeChecked();await expect(box(b,2)).toBeChecked();await expect(box(a,0)).toBeDisabled();await expect(a.getByText('Deine ausstehende Auswahl: nicht gekauft',{exact:true})).toBeVisible();
  for(const page of [a,b])expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);await a.screenshot({path:info.outputPath('sync-conflict-de.png'),fullPage:true});
  await a.getByRole('button',{name:'Gemeinsamen Stand behalten',exact:true}).click();await expect(a.locator('.sync-conflicts')).toHaveCount(0);await expect(box(a,0)).toBeChecked();
  // Applying an explicit choice creates a new operation at the current revision.
  await de.setOffline(true);await box(a,0).uncheck();await changeQuantity('1.5');await de.setOffline(false);await row(a,0).locator('.ask').click();await expect(a.locator('.sync-conflicts')).toBeVisible();const [resolution]=await Promise.all([a.waitForResponse(response=>response.request().method()==='PATCH'&&response.url().endsWith('/shopping-items/'+items[0].id)),a.getByRole('button',{name:'Meine Auswahl auf den aktuellen Eintrag anwenden',exact:true}).click()]);expect(resolution.status(),await resolution.text()).toBe(200);await expect(a.locator('.sync-conflicts')).toHaveCount(0);await expect(box(b,0)).not.toBeChecked();
  await de.setOffline(true);await box(a,1).uncheck();await expect(a.locator('.sync-status')).toContainText('Lokale Änderungen: 1');await a.locator('.profile-link').click();
  await expect(a.getByText('1 Änderung auf diesem Gerät ist noch nicht übertragen. Sie bleibt gespeichert, bis du hier wieder online bist.',{exact:true})).toBeVisible();
  // Switching needs the server; failing offline must keep both the user and the unsent change.
  await a.getByRole('button',{name:'Benutzer wechseln',exact:true}).click();await expect(a.locator('.account').getByRole('alert')).toBeVisible();expect((await privateCounts(a))[0]).toBe(1);
  await de.setOffline(false);await expect.poll(async()=>(await privateCounts(a))[0]).toBe(0);await expect(box(b,1)).not.toBeChecked();
  await a.getByRole('button',{name:'Benutzer wechseln',exact:true}).click();await expect(a.getByRole('heading',{name:'Wer bist du?',exact:true})).toBeVisible();expect((await a.request.get(origin+'/api/v1/me')).status()).toBe(401);
 }finally{await de.close();await en.close();}
});


for(const language of ['de','en'] as const){
 test(`production public shell and scoped shopping survive a cold offline reload in ${language}`,async({page,context},info)=>{
  const target='http://127.0.0.1:4175',english=language==='en';
  await page.setViewportSize({width:english?390:320,height:english?844:568});if(english)await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'});
  const {root,headers}=await login(page,'offline-'+language,english,target);
  await page.evaluate(async()=>{await navigator.serviceWorker.ready;});
  await expect.poll(()=>page.evaluate(()=>!!navigator.serviceWorker.controller)).toBe(true);
  const created=await page.request.post(target+root+'/plans',{headers,data:{week_start:'2027-01-04',meals:[{local_date:'2027-01-04',slot:'dinner',production_key:'external',manual_title:'Synthetische externe Mahlzeit',diners:[{guest_key:'guest',portions:'1'}]}]}});expect(created.status()).toBe(201);const plan=await created.json();
  const confirmed=await page.request.post(target+root+'/plans/'+plan.id+'/confirm',{headers,data:{expected_revision:plan.revision}});expect(confirmed.status()).toBe(200);
  expect((await page.request.post(target+root+'/plans/'+plan.id+'/shopping/recalculate',{headers,data:{expected_revision:(await confirmed.json()).revision,expected_list_revision:0}})).status()).toBe(200);
  const itemResponse=await page.request.post(target+root+'/shopping-items/manual',{headers,data:{label:'Unveränderter Originaltext',quantity:'1.5',unit:'count'}});expect(itemResponse.status()).toBe(201);const item=await itemResponse.json();
  await page.getByRole('link',{name:english?'Shopping':'Einkauf',exact:true}).click();
  const row=page.locator(`[data-item-id="${item.id}"]`);await expect(row).toBeVisible();await expect.poll(async()=>(await privateCounts(page)).slice(1)).toEqual([1,2]);
  await expect.poll(()=>page.evaluate(async()=>{const db=await new Promise<IDBDatabase>(resolve=>{const request=indexedDB.open('mise-private-v1');request.onsuccess=()=>resolve(request.result);});const me=await new Promise<{ui_language:string;csrf_token:string}>(resolve=>{const request=db.transaction('session').objectStore('session').get(' last');request.onsuccess=()=>resolve(request.result);});db.close();return {language:me.ui_language,csrf:me.csrf_token};})).toEqual({language,csrf:''});
  const cached=await page.evaluate(async()=>{const keys=await caches.keys();return (await Promise.all(keys.map(async key=>(await (await caches.open(key)).keys()).map(request=>new URL(request.url).pathname)))).flat();});
  expect(cached).toContain('/index.html');expect(cached.some(path=>path.startsWith('/api'))).toBe(false);expect(cached.every(path=>path==='/'||path==='/index.html'||path.startsWith('/assets/'))).toBe(true);
  await context.setOffline(true);await page.reload();await expect(row).toBeVisible();await expect(page.locator('.sync-status')).toContainText(english?'Offline':'Offline');
  await expect(page.locator('.list-progress')).not.toContainText(/Alles im Korb|in the basket/);
  await expect(row).toContainText(english?'1.5 pieces':'1,5 Stück');await row.getByRole('checkbox').check();await expect(page.locator('.sync-status')).toContainText(english?'Local changes: 1':'Lokale Änderungen: 1');
  const other=english?'de':'en';await setLanguage(page,other);await expect(row).toContainText(english?'1,5 Stück':'1.5 pieces');await expect(row.getByRole('heading',{name:'Unveränderter Originaltext',exact:true})).toBeVisible();
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);await page.screenshot({path:info.outputPath('offline-'+language+'.png'),fullPage:true});
  await context.setOffline(false);await expect.poll(async()=>(await privateCounts(page))[0]).toBe(0);await expect(row.getByRole('checkbox')).toBeChecked();
  const result=await (await page.request.get(target+root+'/plans/'+plan.id+'/shopping')).json();expect(result.sections.flatMap((section:{items:{id:string}[]})=>section.items).find((value:{id:string})=>value.id===item.id).purchased_qty).toBe('1.5');
  // A manual meal still has unresolved ingredients even when all visible items are checked.
  await expect(page.locator('.list-progress')).toContainText('1 / 1');
  await expect(page.locator('.shopping-conflicts')).toBeVisible();
  await expect(page.locator('.list-progress')).not.toContainText(/Alles im Korb|in the basket/);
  await context.setOffline(true);await row.getByRole('checkbox').uncheck();await expect(page.locator('.sync-status')).toContainText(english?'Lokale Änderungen: 1':'Local changes: 1');
  // A different user on the same browser never sees or discards the unsent change; it is sent once its owner returns.
  await page.route('**/shopping-items/*',route=>route.abort());await context.setOffline(false);
  await openAs(page,'library-'+language,'#shopping',target);await expect(row).toHaveCount(0);expect((await privateCounts(page))[0]).toBe(1);
  await page.unroute('**/shopping-items/*');await openAs(page,'offline-'+language,'#shopping',target);
  await expect.poll(async()=>(await privateCounts(page))[0]).toBe(0);await expect(row.getByRole('checkbox')).not.toBeChecked();
 });
}

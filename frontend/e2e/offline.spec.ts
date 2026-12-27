import {test,expect,type BrowserContext,type Page} from '@playwright/test';
import {openAs,setLanguage,violations} from './session';

// The production build with its service worker; the development server has none.
const origin='http://127.0.0.1:4175';
async function login(page:Page,name:string){await openAs(page,name,'#library',origin);return session(page);}
async function session(page:Page){const me=await (await page.request.get(origin+'/api/v1/me')).json();return {root:`${origin}/api/v1/households/${me.households[0].id}`,headers:{origin,'x-csrf-token':me.csrf_token}};}
async function stored(page:Page,name:'responses'|'actions'|'queue'){return page.evaluate(async store=>{
 const db=await new Promise<IDBDatabase>((resolve,reject)=>{const request=indexedDB.open('mise-private-v1');request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error);});
 const rows=await new Promise<{path?:string}[]>((resolve,reject)=>{const request=db.transaction(store).objectStore(store).getAll();request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error);});db.close();return rows.map(row=>row.path??'entry');
},name);}
/** Requests hang without an answer, as they do away from home while the VPN is off. */
async function leaveHome(context:BrowserContext){await context.route('**/api/**',()=>new Promise(()=>{}));}
async function returnHome(context:BrowserContext){await context.unroute('**/api/**');}
function monday(weeks=0){const date=new Date();date.setUTCDate(date.getUTCDate()-(date.getUTCDay()+6)%7+7*weeks);return date.toISOString().slice(0,10);}

for(const language of ['de','en'] as const)test(`an evening without a connection is recorded and shared later in ${language}`,async({browser},info)=>{
 test.setTimeout(150_000);const english=language==='en';const say=(german:string,other:string)=>english?other:german;
 const context=await browser.newContext({viewport:english?{width:390,height:844}:{width:320,height:568},colorScheme:english?'dark':'light'});const peerContext=await browser.newContext();context.setDefaultTimeout(10_000);
 try{
  const page=await context.newPage();const {root,headers}=await login(page,'everyday-'+language);if(english)await setLanguage(page,'en');
  const post=async(path:string,data:object)=>{const response=await page.request.post(root+path,{headers,data});expect(response.ok(),path+await response.text()).toBe(true);return response.json();};
  const read=async(path:string)=>(await page.request.get(root+path)).json();
  const [recipe]=(await read('/recipes')).items;const version=(await read('/recipes/'+recipe.id)).recipe_version_id;const members=await read('/members');
  const round=await post('/rounds',{week_start:monday(1),membership_ids:members.map((member:{membership_id:string})=>member.membership_id),recipe_ids:[recipe.id]});
  const draft=await post('/plans',{week_start:monday(),meals:[{local_date:monday(),slot:'dinner',production_key:'a',recipe_version_id:version,diners:[{guest_key:'synthetic-guest',portions:'1'}]}]});
  const plan=await post(`/plans/${draft.id}/confirm`,{expected_revision:draft.revision});await post(`/plans/${plan.id}/shopping/recalculate`,{expected_revision:plan.revision,expected_list_revision:0});
  await page.evaluate(()=>navigator.serviceWorker.ready.then(()=>{}));await page.reload();
  // Only the library is visible, so the copies prove that preparation needs no visit to the other screens.
  await expect.poll(()=>stored(page,'responses'),{timeout:30_000}).toEqual(expect.arrayContaining([`/plans/${plan.id}/recipes`,`/plans/${plan.id}/outcomes`,'/lots','/cooking/finished-food','/rounds/week?week_start='+monday(1)]));
  await expect.poll(async()=>(await stored(page,'responses')).some(path=>path.endsWith('/cooking-inputs'))).toBe(true);
  await page.getByRole('link',{name:say('Einkauf','Shopping'),exact:true}).click();await expect(page.locator('.manual-add')).toBeVisible();

  await leaveHome(context);const opened=Date.now();await page.reload();
  await page.getByRole('link',{name:say('Woche','Week'),exact:true}).click();const meal=page.locator('.planned-meal');await expect(meal).toContainText('Unterwegs-Testgericht');
  expect(Date.now()-opened).toBeLessThan(10_000);
  const status=page.locator('.offline-status');await expect(status).toContainText(say('Offline. So war es am','Offline. This is how it was on'));
  await expect(page.getByRole('button',{name:say('Mahlzeit hinzufügen','Add meal'),exact:true})).toBeDisabled();
  // The message is a small button in the header, on a phone and on a wide window.
  const size=page.viewportSize()!;
  for(const viewport of [{width:1280,height:800},size]){await page.setViewportSize(viewport);await expect(status).toBeInViewport({ratio:1});expect((await status.boundingBox())!.height).toBeLessThanOrEqual(45);
   // The icon stands free between the logo and the avatar, and the logo stays where it is without it.
   expect(await page.evaluate(()=>{const chip=document.querySelector<HTMLElement>('.offline-status')!,brand=document.querySelector('.brand')!,box=chip.getBoundingClientRect(),place=brand.getBoundingClientRect().left;
    chip.style.display='none';const alone=brand.getBoundingClientRect().left;chip.style.display='';
    return {logo:box.left>=brand.getBoundingClientRect().right,avatar:box.right<=document.querySelector('.profile-link .avatar')!.getBoundingClientRect().left,still:place===alone};})).toEqual({logo:true,avatar:true,still:true});
   await page.screenshot({path:info.outputPath(`chip-${viewport.width}-${language}.png`)});}
  await status.click();await expect(page.getByRole('dialog')).toContainText(say('So war es am','This is how it was on'));await page.evaluate(()=>Promise.all(document.getAnimations().map(animation=>animation.finished.catch(()=>{}))));await page.screenshot({path:info.outputPath(`chip-open-${language}.png`)});await page.keyboard.press('Escape');await expect(page.getByRole('dialog')).toHaveCount(0);
  const unfold=async()=>{const toggle=meal.locator('.meal-toggle');if(await toggle.getAttribute('aria-expanded')!=='true')await toggle.click();};await unfold();
  await meal.getByText(say('Rezept anzeigen','Show recipe'),{exact:true}).click();await expect(meal).toContainText('200 g Testnudeln');await expect(meal).toContainText('Zutaten mischen.');

  // Cook and then eat food the server has never heard of.
  await meal.getByRole('button',{name:say('Gekocht eintragen','Record cooking'),exact:true}).click();
  await meal.getByLabel(say('Ohne Vorrat eintragen','Record without stock'),{exact:true}).check();
  await meal.getByLabel(say('Wie lange ist es haltbar?','How long does it keep?'),{exact:true}).selectOption('not_required');
  await meal.locator('form input[type=checkbox][required]').last().check();
  await meal.getByRole('button',{name:say('Als gekocht speichern','Save as cooked'),exact:true}).click();
  await expect(status).toContainText(say('1 Eintrag wartet auf die Verbindung','1 entry is waiting for the connection'));await expect(meal).toContainText(say('Wartet auf Verbindung','Waiting for connection'));
  await meal.getByRole('button',{name:say('Gegessen eintragen','Record eating'),exact:true}).click();await meal.getByRole('button',{name:say('Als gegessen speichern','Save as eaten'),exact:true}).click();
  await expect(status).toContainText(say('2 Einträge warten auf die Verbindung','2 entries are waiting for the connection'));
  expect(await violations(page)).toEqual([]);await page.screenshot({path:info.outputPath(`week-${language}.png`),fullPage:true});

  await page.getByRole('link',{name:say('Entdecken','Discover'),exact:true}).click();const favorite=page.locator('[data-choice=favorite]'),later=page.locator('.segments button:last-child[aria-pressed=false]');
  // From Friday on, Discover opens on the next week by itself, and the week buttons vanish as soon as its card is there.
  await expect(favorite.or(later)).toBeVisible();if(await later.isVisible())await later.click();
  await favorite.click();await expect(page.getByRole('heading',{name:say('Deine Auswahl ist hier gespeichert','Your choices are saved here'),exact:true})).toBeVisible();await expect(page.locator('.own-choices')).toContainText('Unterwegs-Testgericht');
  await page.getByRole('link',{name:say('Einkauf','Shopping'),exact:true}).click();
  await page.getByText(say('Eintrag ergänzen','Add an item'),{exact:true}).first().click();const form=page.getByRole('form',{name:say('Eintrag ergänzen','Add an item'),exact:true});
  for(const label of ['Synthetische Hafermilch','Synthetischer Irrtum']){await form.getByLabel(say('Bezeichnung','Name'),{exact:true}).fill(label);await form.getByLabel(say('Menge','Quantity'),{exact:true}).fill('2');await form.getByRole('button').click();await expect(page.locator('.waiting-items')).toContainText(label);}
  await page.getByLabel(say('Gekauft: Synthetische Hafermilch','Bought: Synthetische Hafermilch'),{exact:true}).check();
  await page.getByRole('button',{name:say('Synthetischer Irrtum entfernen','Remove Synthetischer Irrtum'),exact:true}).click();await expect(page.locator('.waiting-items')).not.toContainText('Irrtum');
  expect(await violations(page)).toEqual([]);await page.screenshot({path:info.outputPath(`shopping-${language}.png`),fullPage:true});
  // Nothing is lost when the app is closed and opened again without a connection.
  await page.reload();await expect(page.getByLabel(say('Gekauft: Synthetische Hafermilch','Bought: Synthetische Hafermilch'),{exact:true})).toBeChecked();expect(await stored(page,'actions')).toHaveLength(4);
  expect((await read(`/plans/${plan.id}/outcomes`))[0].revision).toBe(0);

  await returnHome(context);await expect.poll(async()=>[...await stored(page,'actions'),...await stored(page,'queue')].length,{timeout:30_000}).toBe(0);
  const [outcome]=await read(`/plans/${plan.id}/outcomes`);expect([outcome.closed,outcome.consumed_quantity]).toEqual([true,'1']);
  const foods=await read('/cooking/finished-food');expect(foods).toHaveLength(1);expect(foods[0].status).toBe('consumed');
  expect((await read('/rounds/'+round.id)).own_choices.map((item:{recipe:{id:string};choice:string})=>[item.recipe.id,item.choice])).toEqual([[recipe.id,'favorite']]);
  const items=async()=>(await read(`/plans/${plan.id}/shopping`)).sections.flatMap((section:{items:{label:string;checked:boolean;manual:boolean}[]})=>section.items).filter((item:{manual:boolean})=>item.manual);
  await expect.poll(async()=>(await items()).map((item:{label:string;checked:boolean})=>[item.label,item.checked])).toEqual([['Synthetische Hafermilch',true]]);
  await expect(status).toHaveCount(0);

  // Someone else changes the same meal while this phone is away.
  const peer=await login(await peerContext.newPage(),'everyday-peer-'+language);
  await page.getByRole('link',{name:say('Woche','Week'),exact:true}).click();await expect(meal).toContainText('Unterwegs-Testgericht');await unfold();await leaveHome(context);
  await meal.getByRole('button',{name:say('Wieder öffnen','Reopen'),exact:true}).click();await expect(status).toContainText(say('1 Eintrag wartet','1 entry is waiting'),{timeout:40_000});
  const path=`${peer.root}/meal-events/${plan.meals[0].event_id}/outcome`;let revision=outcome.revision;
  for(const closed of [false,true]){const response=await page.request.put(path,{headers,data:{client_operation_id:crypto.randomUUID(),expected_revision:revision,closed}});expect(response.status(),await response.text()).toBe(200);revision+=1;}
  await returnHome(context);await expect(page.locator('.offline-status.review')).toBeVisible({timeout:30_000});await page.screenshot({path:info.outputPath(`chip-review-${language}.png`)});await page.locator('.offline-status').click();const review=page.getByRole('region',{name:say('Gespeicherte Einträge prüfen','Review saved entries'),exact:true});await expect(review).toBeVisible({timeout:30_000});
  expect((await read(`/plans/${plan.id}/outcomes`))[0]).toMatchObject({closed:true,revision});
  expect(await violations(page)).toEqual([]);await page.screenshot({path:info.outputPath(`review-${language}.png`),fullPage:true});
  await review.getByRole('button',{name:say('Meinen Eintrag trotzdem speichern','Save my entry anyway'),exact:true}).click();await expect(review).toHaveCount(0);await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect.poll(async()=>(await read(`/plans/${plan.id}/outcomes`))[0].closed).toBe(false);
 }finally{await context.close();await peerContext.close();}
});

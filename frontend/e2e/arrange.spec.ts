import {test,expect,type Page} from '@playwright/test';
import {fits,openAs,setLanguage,violations} from './session';

const day=(index:number)=>`2027-01-${String(4+index).padStart(2,'0')}`;
/** Seven dinners, and lunch from the evening before. */
async function plan(page:Page){
 const me=await (await page.request.get('/api/v1/me')).json();const root=`/api/v1/households/${me.households[0].id}`;const headers={origin:'http://127.0.0.1:4174','x-csrf-token':me.csrf_token};
 const diners=[{guest_key:'guest',portions:'1'}];
 const meals=[...'ABCDEFG'].flatMap((dish,index)=>['dinner',...(index<6?['lunch']:[])].map(slot=>({local_date:day(slot==='lunch'?index+1:index),slot,production_key:dish,manual_title:'Gericht '+dish,diners})));
 const response=await page.request.post(root+'/plans',{headers,data:{week_start:day(0),meals}});expect(response.status(),await response.text()).toBe(201);const {id}=await response.json();
 const saved=async()=>(await (await page.request.get(root+'/plans/'+id)).json());return {root,headers,id,saved};
}
type Saved={meals:{local_date:string;slot:string;title:string}[]};
const order=(value:Saved,slot:string)=>Array.from({length:7},(_,index)=>value.meals.filter(meal=>meal.slot===slot&&meal.local_date===day(index)).map(meal=>meal.title.slice(-1)).join('+')||'-').join('');
const shown=(page:Page)=>page.evaluate(()=>[...document.querySelectorAll('[data-day]')].map(day=>[...day.querySelectorAll('.planned-meal')].find(row=>/Abendessen|Dinner/.test(row.textContent!))?.querySelector('.meal-toggle>span:last-of-type')!.firstChild!.textContent!.slice(-1)??'-').join(''));

for(const language of ['de','en'] as const)test(`a finger rearranges the week at once and lunch follows dinner in ${language}`,async({browser},info)=>{
 test.setTimeout(90_000);const en=language==='en';
 const context=await browser.newContext({baseURL:'http://127.0.0.1:4174',viewport:en?{width:390,height:844}:{width:320,height:568},hasTouch:true,isMobile:true,colorScheme:en?'dark':'light'});
 try{
  const page=await context.newPage();await openAs(page,'arrange-'+language);if(en)await setLanguage(page,'en');const {saved}=await plan(page);
  await page.getByRole('link',{name:en?'Week':'Woche',exact:true}).click();await expect(page.locator('.planned-meal')).toHaveCount(13);
  const client=await context.newCDPSession(page);
  const touch=(type:string,x=0,y=0)=>client.send('Input.dispatchTouchEvent',{type:type as 'touchStart',touchPoints:type==='touchEnd'?[]:[{x,y}]});
  const dinner=(index:number)=>page.locator(`[data-day="${day(index)}"] .planned-meal`).last();
  const at=async(index:number)=>{const box=(await dinner(index).locator('.meal-row').boundingBox())!;return {x:box.x+box.width/2,y:box.y+box.height/2};};
  const scroll=()=>page.evaluate(()=>document.querySelector('.app-scroll')!.scrollTop);
  // Saving is slow, as on a weak connection. The week must not wait for it.
  let sent=0;await page.route('**/plans/*',async route=>{if(route.request().method()==='PATCH'){sent+=1;await new Promise(resolve=>setTimeout(resolve,1_200));}await route.continue().catch(()=>{});});
  await dinner(0).scrollIntoViewIfNeeded();

  // A quick swipe over a meal scrolls the page and moves nothing.
  const free=await at(1);await touch('touchStart',free.x,free.y);for(let step=1;step<=6;step++)await touch('touchMove',free.x,free.y-step*18);await touch('touchEnd');await page.waitForTimeout(500);
  expect(await scroll()).toBeGreaterThan(30);expect(sent).toBe(0);await expect(page.locator('.lifting')).toHaveCount(0);

  // Holding a meal lifts it from anywhere on its row; the page stays still while it follows the finger.
  await dinner(0).scrollIntoViewIfNeeded();const from=await at(0),to=await at(1);const before=await scroll();
  await touch('touchStart',from.x,from.y);await page.waitForTimeout(320);await expect(page.locator('.lifting')).toHaveCount(1);
  for(let step=1;step<=8;step++)await touch('touchMove',from.x,from.y+(to.y-from.y)*step/8);await page.waitForTimeout(60);
  const held=(await page.locator('.lifting').boundingBox())!;expect(Math.abs(held.y+held.height/2-to.y)).toBeLessThan(6);
  await expect(page.locator('[data-target]')).toHaveAttribute('data-day',day(1));expect(await violations(page)).toEqual([]);await page.screenshot({path:info.outputPath(`dragging-${language}.png`)});
  if(await page.evaluate(()=>document.querySelector('.app-scroll')!.clientHeight>700))expect(await scroll()).toBe(before);
  await touch('touchEnd');expect(await shown(page)).toBe('BACDEFG');expect(sent).toBeLessThan(2);
  await expect(page.locator('.meal-detail:not([hidden])')).toHaveCount(0);

  // The next move starts before the first one is saved, and both arrive in order.
  await dinner(2).locator('.grip').scrollIntoViewIfNeeded();await dinner(2).locator('.grip').tap();
  const sheet=page.getByRole('dialog');await expect(sheet).toContainText(en?'trades with Gericht D':'tauscht mit Gericht D');await sheet.getByRole('button',{name:en?/7 Jan/:/07\.01/}).click();
  expect(await shown(page)).toBe('BADCEFG');
  await expect.poll(async()=>order(await saved(),'dinner'),{timeout:10_000}).toBe('BADCEFG');expect(order(await saved(),'lunch')).toBe('-BADCEF');
  // The message lies over the page and takes back the last move.
  const notice=page.locator('.move-notice');await expect(notice).toBeInViewport();await page.screenshot({path:info.outputPath(`moved-${language}.png`)});const place=async()=>(await page.locator(`[data-day="${day(3)}"]`).boundingBox())!.y;const settled=await place();
  await notice.getByRole('button').tap();await expect(notice).toHaveCount(0);expect(await place()).toBeCloseTo(settled,0);expect(await shown(page)).toBe('BACDEFG');
  await expect.poll(async()=>order(await saved(),'lunch'),{timeout:10_000}).toBe('-BACDEF');
  expect(await fits(page)).toBe(true);expect(await violations(page)).toEqual([]);

  // At the edge the page scrolls along, so Monday reaches Sunday in one go.
  await page.setViewportSize({width:320,height:568});await dinner(0).scrollIntoViewIfNeeded();const start=await at(0);await touch('touchStart',start.x,start.y);await page.waitForTimeout(320);
  const bottom=(await page.locator('.main-navigation').boundingBox())!.y-12;for(let step=1;step<=6;step++)await touch('touchMove',start.x,start.y+(bottom-start.y)*step/6);
  await expect(dinner(6)).toBeInViewport({ratio:.9,timeout:10_000});const last=await at(6);await touch('touchMove',last.x,last.y);await page.waitForTimeout(80);const end=await at(6);await touch('touchMove',end.x,end.y);await touch('touchEnd');
  expect(await shown(page)).toBe('GACDEFB');await expect.poll(async()=>order(await saved(),'lunch'),{timeout:10_000}).toBe('-GACDEF');
 }finally{await context.close();}
});

test('a move survives another person’s change and gives way when it no longer fits',async({page},info)=>{
 await openAs(page,'arrange-de');const {root,headers,id,saved}=await plan(page);
 await page.getByRole('link',{name:'Woche',exact:true}).click();await page.locator('#active-plan').selectOption(id);await expect(page.locator('.planned-meal')).toHaveCount(13);
 const meals=async()=>await saved() as Saved&{revision:number;meals:{id:string;locked:boolean}[]};
 const lock=async(title:string)=>{const now=await meals();const meal=now.meals.find(value=>value.slot==='dinner'&&value.title===title)! as unknown as {id:string};expect((await page.request.patch(root+'/plans/'+id,{headers,data:{expected_revision:now.revision,locks:{[meal.id]:true}}})).status()).toBe(200);};
 const move=async(index:number,to:RegExp)=>{await page.locator(`[data-day="${day(index)}"] .planned-meal`).last().locator('.grip').click();await page.getByRole('dialog').getByRole('button',{name:to}).click();};
 // Adding a lunch starts with what the evening before leaves; a dinner starts with a recipe.
 await page.getByRole('button',{name:'Mahlzeit hinzufügen',exact:true}).click();const source=page.getByLabel('Rezept oder eigene Mahlzeit',{exact:true});await expect(source).toHaveValue('recipe');
 await page.getByLabel('Tag der Mahlzeit',{exact:true}).selectOption(day(3));await page.getByLabel('Mahlzeit',{exact:true}).selectOption('lunch');await expect(source).toHaveValue('existing');await expect(page.locator('form option:checked').filter({hasText:'Gericht C'})).toHaveCount(1);
 await page.getByRole('button',{name:'Abbrechen',exact:true}).click();
 await page.setViewportSize({width:1280,height:800});await page.locator('.day').first().scrollIntoViewIfNeeded();await page.screenshot({path:info.outputPath('week-1280.png')});
 await lock('Gericht F');await move(0,/06\.01/);await expect.poll(async()=>order(await meals(),'dinner')).toBe('CBADEFG');await expect(page.getByRole('alert')).toHaveCount(0);
 await lock('Gericht B');await move(1,/08\.01/);await expect(page.getByRole('alert')).toContainText('Jemand hat diese Mahlzeit inzwischen geändert.');
 expect(order(await meals(),'dinner')).toBe('CBADEFG');await expect.poll(()=>shown(page)).toBe('CBADEFG');
});

test('moves are saved after leaving the week, and nothing is confirmed on top of a failed one',async({page})=>{
 await openAs(page,'arrange-en');await setLanguage(page,'de');const {id,saved}=await plan(page);
 const open=async()=>{await page.getByRole('link',{name:'Woche',exact:true}).click();await page.locator('#active-plan').selectOption(id);await expect(page.locator('.planned-meal')).toHaveCount(13);};await open();
 const move=async(index:number,to:RegExp)=>{await page.locator(`[data-day="${day(index)}"] .planned-meal`).last().locator('.grip').click();await page.getByRole('dialog').getByRole('button',{name:to}).click();};
 await page.route('**/plans/*',async route=>{if(route.request().method()==='PATCH')await new Promise(resolve=>setTimeout(resolve,900));await route.continue();});
 await move(0,/05\.01/);await move(2,/07\.01/);await page.getByRole('link',{name:'Einkauf',exact:true}).click();
 await open();expect(await shown(page)).toBe('BADCEFG');expect(order(await saved(),'dinner')).toBe('BADCEFG');
 await page.unroute('**/plans/*');let confirmed=0;page.on('request',request=>{if(request.url().endsWith('/confirm'))confirmed+=1;});
 await page.route('**/plans/*',async route=>{if(route.request().method()!=='PATCH')return route.continue();await new Promise(resolve=>setTimeout(resolve,900));await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:{code:'DATABASE_UNAVAILABLE'}})});});
 await move(4,/09\.01/);expect(await shown(page)).toBe('BADCFEG');await page.getByRole('button',{name:'Wochenplan bestätigen',exact:true}).click();
 await expect(page.getByRole('alert')).toBeVisible();expect(await shown(page)).toBe('BADCEFG');expect(confirmed).toBe(0);expect((await saved()).state).toBe('draft');
});

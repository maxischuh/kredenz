import {test,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {openAs,setLanguage} from './session';

for(const language of ['de','en'] as const){
 test(`cooked, eaten, leftovers and ingredient shelf life in ${language}`,async({page},testInfo)=>{
  test.setTimeout(120_000);const en=language==='en';const say=(german:string,english:string)=>en?english:german;
  await page.setViewportSize({width:320,height:568});await openAs(page,'cooking-'+language);
  await expect(page.getByRole('link',{name:'Einkauf',exact:true})).toBeVisible();
  if(en)await setLanguage(page,'en');
  // Mapping, stock and planning have their own UI flows; prepare them through the API.
  const me=await (await page.request.get('/api/v1/me')).json();const root=`/api/v1/households/${me.households[0].id}`;
  const headers={'origin':'http://127.0.0.1:4174','x-csrf-token':me.csrf_token};
  const send=async(method:'post'|'put',path:string,data:unknown,status:number)=>{const response=await page.request[method](root+path,{headers,data});expect(response.status(),await response.text()).toBe(status);return response.json();};
  const read=async(path:string)=>(await page.request.get(root+path)).json();
  const recipe=(await read('/recipes')).items[0];const purchases=await read('/recipes/'+recipe.id+'/purchases');
  const noodles=await send('post','/ingredients',{name:'Testnudeln',state:'dry',category:'dry_goods',default_unit:'g'},201);
  await send('put','/recipe-ingredients/'+purchases.lines[0].id+'/purchase',{expected_revision:purchases.lines[0].revision,ingredient_id:noodles.id,quantity:'200',unit:'g',confirmed:true},200);
  const inputDeadline=new Date(Date.now()+3*86_400_000).toISOString();
  await send('post','/lots',{ingredient_id:noodles.id,quantity:'1000',unit:'g',available_at:'2026-01-02T00:00:00Z',deadline_policy:'exclusive',use_by:inputDeadline,rule_source:'Synthetic label',storage_confirmed:true},201);
  await send('post','/stores',{name:'Testmarkt'},201);
  const plan=await send('post','/plans',{week_start:'2026-01-05',meals:[
   {local_date:'2026-01-05',slot:'dinner',production_key:'shared',recipe_version_id:purchases.recipe_version_id,diners:[{guest_key:'solo',portions:'1.5'}]},
   {local_date:'2026-01-06',slot:'lunch',production_key:'shared',recipe_version_id:purchases.recipe_version_id,diners:[{guest_key:'solo',portions:'1'}]},
  ]},201);
  await page.getByRole('link',{name:say('Woche','Week'),exact:true}).click();
  await expect(page.locator('.planned-meal')).toHaveCount(2);await expect(page.locator('.meal-log')).toHaveCount(0); // Drafts are not cooked.
  await send('post','/plans/'+plan.id+'/confirm',{expected_revision:plan.revision},200);await page.reload();
  await page.locator('.meal-toggle').first().click();
  await page.locator('.meal-toggle').nth(1).click();
  const dinner=page.locator('.meal-log').first();const lunch=page.locator('.meal-log').nth(1);
  await expect(dinner).toContainText(say('Noch nicht als gekocht eingetragen','Not recorded as cooked yet'));
  await expect(dinner.getByRole('button',{name:say('Gegessen eintragen','Record eating'),exact:true})).toHaveCount(0);

  await dinner.getByRole('button',{name:say('Gekocht eintragen','Record cooking'),exact:true}).click();
  const cooked=dinner.getByRole('form',{name:say('Koch-Testgericht als gekocht eintragen','Record cooking Koch-Testgericht'),exact:true});
  const used=dinner.getByLabel('Testnudeln (g)',{exact:true});await expect(used).toHaveValue('500');
  await expect(cooked).toContainText('1 Prise Testsalz');
  const made=cooked.getByLabel(say('Gekochte Portionen','Servings made'),{exact:true});await expect(made).toHaveValue(say('2,5','2.5'));
  await used.fill(say('450,5','450.5'));await made.fill('3');
  await setLanguage(page,en?'de':'en');
  await expect(used).toHaveValue(say('450.5','450,5'));
  await setLanguage(page,language);
  const save=cooked.getByRole('button',{name:say('Als gekocht speichern','Save as cooked'),exact:true});
  const policy=cooked.getByLabel(say('Wie lange ist es haltbar?','How long does it keep?'),{exact:true});
  await expect(policy).toHaveValue(''); // No deadline is ever preselected.
  await policy.selectOption('not_required');await cooked.getByLabel(say('Reste werden passend gelagert, und dafür ist genug Platz.','Leftovers are stored properly and there is enough space for them.'),{exact:true}).check();
  await save.click();
  await expect(cooked.getByRole('alert')).toContainText(say('Das Gericht soll länger haltbar sein als eine verwendete Zutat.','The dish would keep longer than an ingredient you used.'));
  expect((await read('/lots'))[0].quantity).toBe('1000');
  await policy.selectOption('exclusive');
  const useBy=new Date(Date.now()+2*86_400_000);const local=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Berlin',dateStyle:'short',timeStyle:'short'}).format(useBy).replace(' ','T');
  await cooked.getByLabel(say('Zu verbrauchen vor (Europe/Berlin)','Use before (Europe/Berlin)'),{exact:true}).fill(local);
  await expect(cooked.getByText(say('Zeitpunkt wird geprüft …','Checking this time …'),{exact:true})).toHaveCount(0);
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  for(const size of [{width:390,height:844},{width:320,height:568}]){await page.setViewportSize(size);expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);}
  await page.screenshot({path:testInfo.outputPath(`cooked-${language}.png`),fullPage:true});
  let lose=true;const operations:string[]=[];
  await page.route('**/cooking/batches',async route=>{operations.push(route.request().postDataJSON().client_operation_id);if(lose){lose=false;await route.fetch();return route.abort();}return route.continue();});
  // The answer gets lost after saving. The entry counts at once and is sent again by itself under the same ID,
  // so stock is never used twice.
  await save.click();await expect(dinner).toContainText(say('Gekocht: 3 Portionen','Cooked: 3 servings'));
  await expect.poll(()=>operations.length,{timeout:20_000}).toBe(2);expect(operations[0]).toBe(operations[1]);await expect(page.locator('.offline-status')).toHaveCount(0);
  expect((await read('/lots'))[0].quantity).toBe('549.5');expect(await read('/cooking/finished-food')).toHaveLength(1);
  const leftovers=page.getByRole('region',{name:say('Reste','Leftovers'),exact:true});await expect(leftovers).toContainText(say('Übrig: 3 Portionen','Left: 3 servings'));

  await dinner.getByRole('button',{name:say('Gegessen eintragen','Record eating'),exact:true}).click();
  const eaten=dinner.getByRole('form',{name:say('Koch-Testgericht als gegessen eintragen','Record eating Koch-Testgericht'),exact:true});
  await expect(eaten.getByLabel(say('Gegessene Portionen insgesamt','Total servings eaten'),{exact:true})).toHaveValue(say('1,5','1.5'));
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await eaten.getByRole('button',{name:say('Als gegessen speichern','Save as eaten'),exact:true}).click();
  await expect(dinner).toContainText(say('Gegessen: 1,5 Portionen','Eaten: 1.5 servings'));await expect(leftovers).toContainText(say('Übrig: 1,5 Portionen','Left: 1.5 servings'));
  await lunch.getByRole('button',{name:say('Mahlzeit ist ausgefallen','Meal was skipped'),exact:true}).click();await expect(lunch.getByText(say('Ausgefallen','Skipped'),{exact:true})).toBeVisible();
  await lunch.getByRole('button',{name:say('Wieder öffnen','Reopen'),exact:true}).click();await expect(lunch.getByText(say('Ausgefallen','Skipped'),{exact:true})).toHaveCount(0);

  await leftovers.locator('summary').click();const change=leftovers.getByRole('form',{name:say('Reste von Koch-Testgericht ändern','Change leftovers of Koch-Testgericht'),exact:true});
  await change.getByLabel(say('Weggeworfene Portionen','Servings thrown away'),{exact:true}).fill(say('0,5','0.5'));await change.getByLabel(say('Grund','Reason'),{exact:true}).fill('Synthetisch');
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await change.getByRole('button',{name:say('Speichern','Save'),exact:true}).click();await expect(leftovers).toContainText(say('Übrig: 1 Portion','Left: 1 serving'));
  // Freezing pauses the use-by; thawing resumes the time that was left.
  const what=()=>change.getByLabel(say('Was ist passiert?','What happened?'),{exact:true});const submit=()=>change.getByRole('button',{name:say('Speichern','Save'),exact:true}).click();
  const checked=()=>expect(change.getByText(say('Zeitpunkt wird geprüft …','Checking this time …'),{exact:true})).toHaveCount(0);
  if(!await change.isVisible())await leftovers.locator('summary').click();
  await what().selectOption('freeze');await change.getByLabel(say('Lagerort','Storage place'),{exact:true}).fill('Testfach');
  await change.getByLabel(say('Das Essen war abgekühlt und eignet sich zum Einfrieren.','The food had cooled down and is suitable for freezing.'),{exact:true}).check();await checked();await submit();
  await expect(leftovers).toContainText(say('Eingefroren seit','Frozen since'));await expect(leftovers).toContainText('Testfach');
  await expect(lunch.getByRole('button',{name:say('Gegessen eintragen','Record eating'),exact:true})).toHaveCount(0);
  const reminder=say('Dafür liegt etwas im Gefrierfach.','There is food in the freezer for this meal.');await expect(lunch).toContainText(reminder);await expect(dinner).not.toContainText(reminder);
  const before=(await read('/cooking/finished-food'))[0].history;
  if(!await change.isVisible())await leftovers.locator('summary').click();
  await what().selectOption('thaw');await change.getByLabel(say('Das Essen war durchgehend gefroren und ist sicher aufgetaut.','The food stayed frozen throughout and was thawed safely.'),{exact:true}).check();await checked();
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:testInfo.outputPath(`thaw-${language}.png`),fullPage:true});await submit();
  await expect(lunch.getByRole('button',{name:say('Gegessen eintragen','Record eating'),exact:true})).toBeVisible();
  await expect(lunch).not.toContainText(reminder);
  const after=(await read('/cooking/finished-food'))[0].history;
  expect(Date.parse(after.use_by)-Date.parse(after.thawed_at)).toBe(Date.parse(before.use_by)-Date.parse(before.frozen_at));
  if(!await change.isVisible())await leftovers.locator('summary').click();
  await what().selectOption('move');await change.getByLabel(say('Lagerort','Storage place'),{exact:true}).fill('Testregal');await submit();await expect(leftovers).toContainText('Testregal');
  for(const action of ['quarantine','release']){
   if(!await change.isVisible())await leftovers.locator('summary').click();
   await what().selectOption(action);
   await change.getByLabel(say('Grund','Reason'),{exact:true}).fill('Synthetic storage review');
   await submit();
   const warning=page.locator('.leftover-warnings');
   if(action==='quarantine'){
    await expect(warning).toContainText(say('Zurückgestellt','Set aside'));
    await warning.getByRole('button').click();
    await expect(leftovers.getByRole('heading').first()).toBeFocused();
   }else await expect(warning).toHaveCount(0);
  }
  // A dish cooked from ingredients that are not tracked as stock.
  await lunch.getByRole('button',{name:say('Weitere Kochmenge eintragen','Record another batch'),exact:true}).click();
  const extra=lunch.getByRole('form',{name:say('Koch-Testgericht als gekocht eintragen','Record cooking Koch-Testgericht'),exact:true});
  await extra.getByRole('button',{name:say('Testnudeln nicht verwendet','Testnudeln was not used'),exact:true}).click();
  await extra.getByLabel(say('Ohne Vorrat eintragen','Record without stock'),{exact:true}).check();
  await extra.getByLabel(say('Gekochte Portionen','Servings made'),{exact:true}).fill('2');
  await extra.getByLabel(say('Wie lange ist es haltbar?','How long does it keep?'),{exact:true}).selectOption('not_required');
  await extra.getByLabel(say('Reste werden passend gelagert, und dafür ist genug Platz.','Leftovers are stored properly and there is enough space for them.'),{exact:true}).check();
  await expect(extra.getByText(say('Zeitpunkt wird geprüft …','Checking this time …'),{exact:true})).toHaveCount(0);
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await extra.getByRole('button',{name:say('Als gekocht speichern','Save as cooked'),exact:true}).click();await expect(leftovers.locator('.leftover')).toHaveCount(2);
  expect((await read('/lots'))[0].quantity).toBe('549.5');
  const spare=leftovers.locator('.leftover').filter({hasText:say('Übrig: 2 Portionen','Left: 2 servings')});await spare.locator('summary').click();
  await spare.getByLabel(say('Grund','Reason'),{exact:true}).fill('Synthetisch');await spare.getByRole('button',{name:say('Speichern','Save'),exact:true}).click();await expect(leftovers.locator('.leftover')).toHaveCount(1);
  await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'});expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await page.screenshot({path:testInfo.outputPath(`eaten-dark-${language}.png`),fullPage:true});
  // The remaining serving is offered when planning another meal.
  await page.getByRole('button',{name:say('Mahlzeit hinzufügen','Add meal'),exact:true}).click();
  await page.getByLabel(say('Rezept oder eigene Mahlzeit','Recipe or manual meal'),{exact:true}).selectOption('existing');
  await expect(page.getByLabel(say('Kochmenge auswählen','Select cooking batch'),{exact:true}).locator('option').filter({hasText:'Koch-Testgericht'})).toContainText(say('übrig: 1 Portion','1 serving left'));

  await page.getByRole('link',{name:say('Einkauf','Shopping'),exact:true}).click();await page.locator('.tools-toggle').click();await page.getByRole('button',{name:say('Läden','Stores'),exact:true}).click();
  const stores=page.getByRole('region',{name:say('Läden','Stores'),exact:true});
  await stores.getByLabel(say('Eigene Zutaten durchsuchen','Search your ingredients'),{exact:true}).fill('Testnudeln');await stores.getByRole('button',{name:say('Suchen','Search'),exact:true}).click();
  await stores.getByLabel(say('Zutat und Zustand','Ingredient and state'),{exact:true}).selectOption(noodles.id);
  await stores.locator('summary').filter({hasText:say('Haltbarkeit nach dem Einkauf','Shelf life after purchase')}).click();
  const shelf=stores.getByRole('form',{name:say('Haltbarkeit nach dem Einkauf','Shelf life after purchase'),exact:true});
  await expect(shelf).toContainText(say('Noch nicht angegeben','Not set yet'));
  await shelf.getByLabel(say('Verdirbt diese Zutat?','Does this ingredient spoil?'),{exact:true}).selectOption('yes');
  const days=shelf.getByLabel(say('Haltbar in Tagen ab Einkauf','Days it keeps after purchase'),{exact:true});const store=shelf.getByRole('button',{name:say('Haltbarkeit speichern','Save shelf life'),exact:true});
  await days.fill('0');await store.click();await expect(shelf.getByRole('alert')).toHaveText(say('Gib ganze Tage zwischen 1 und 3650 ein.','Enter whole days between 1 and 3650.'));
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:testInfo.outputPath(`shelf-life-${language}.png`),fullPage:true});
  // A refresh triggered by another device must not discard unsaved input.
  await days.fill('4');await Promise.all([page.waitForResponse(response=>response.url().endsWith('/perishability')&&response.request().method()==='GET'),page.getByRole('button',{name:say('Aktuellen Stand laden','Refresh current data'),exact:true}).click()]);
  await expect(days).toHaveValue('4');
  const [stored]=await Promise.all([page.waitForResponse(response=>response.url().endsWith('/perishability')&&response.request().method()==='PUT'),store.click()]);expect(stored.status()).toBe(200);
  expect(await read('/ingredients/'+noodles.id+'/perishability')).toMatchObject({revision:1,perishable:true,shelf_life_days:4});
 });
}

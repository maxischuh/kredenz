import {test,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {openAs,setLanguage} from './session';

for(const language of ['de','en'] as const){
 test(`unchecked weekly alternatives preserve locks, demand and draft boundaries in ${language}`,async({page},info)=>{
  const english=language==='en';await page.setViewportSize({width:320,height:568});await openAs(page,'variants-'+language);await expect(page.getByRole('link',{name:'Woche',exact:true})).toBeVisible();if(english)await setLanguage(page,'en');
  const me=await (await page.request.get('/api/v1/me')).json();const root=`/api/v1/households/${me.households[0].id}`;const headers={origin:'http://127.0.0.1:4174','x-csrf-token':me.csrf_token};
  const members=await (await page.request.get(root+'/members')).json();const self=members.find((member:{user_id:string})=>member.user_id===me.user_id).membership_id;
  const collection=await (await page.request.get(root+'/recipes')).json();const recipes:Record<string,{id:string;version:string}>={};
  const createdIngredient=await page.request.post(root+'/ingredients',{headers,data:{name:'Testzutat',state:'raw',default_unit:'g',category:'produce'}});expect(createdIngredient.status()).toBe(201);const ingredient=await createdIngredient.json();
  for(const card of collection.items){const inputs=await (await page.request.get(root+'/recipes/'+card.id+'/purchases')).json();const line=inputs.lines[0];const alpha=card.title==='Varianten-Alpha';
   expect((await page.request.put(root+'/recipe-ingredients/'+line.id+'/purchase',{headers,data:{expected_revision:line.revision,ingredient_id:ingredient.id,quantity:alpha?'100':'200',unit:'g',confirmed:true}})).status()).toBe(200);recipes[alpha?'alpha':'beta']={id:card.id,version:inputs.recipe_version_id};
  }
  const voteRound=await page.request.post(root+'/rounds',{headers,data:{week_start:'2027-01-04',membership_ids:[self],recipe_ids:Object.values(recipes).map(recipe=>recipe.id)}});expect(voteRound.status()).toBe(201);const roundId=(await voteRound.json()).id;
  for(const key of ['alpha','beta'])expect((await page.request.put(root+'/rounds/'+roundId+'/votes/'+recipes[key].id,{headers,data:{choice:key==='alpha'?'favorite':'yes'}})).status()).toBe(200);
  const draftResponse=await page.request.post(root+'/plans',{headers,data:{week_start:'2027-01-04',round_id:roundId,meals:['2027-01-04','2027-01-05'].map((day,index)=>({local_date:day,slot:'dinner',production_key:'batch-'+index,recipe_version_id:recipes.beta.version,diners:[{membership_id:self,portions:'1'},{guest_key:'synthetic-guest',portions:'0.5'}]}))}});expect(draftResponse.status()).toBe(201);const draft=await draftResponse.json();
  const confirmation=await page.request.post(root+'/plans/'+draft.id+'/confirm',{headers,data:{expected_revision:draft.revision}});expect(confirmation.status()).toBe(200);const original=await confirmation.json();
  const originalShopping=await (await page.request.get(root+'/plans/'+original.id+'/shopping')).json();
  await page.getByRole('link',{name:english?'Week':'Woche',exact:true}).click();await page.locator('.alternatives > summary').click();const panel=page.locator('.variants-panel');await expect(panel).toBeVisible();
  await panel.getByText(english?'Weights and search budget':'Gewichte und Suchbudget',{exact:true}).click();
  const weight=panel.getByLabel(english?'Weight for Preference':'Gewicht für Vorlieben',{exact:true});await weight.fill('25');const budget=panel.getByLabel(english?'Optional search budget (1 to 10,000)':'Optionales Suchbudget (1 bis 10.000)',{exact:true});await budget.fill('1');
  await setLanguage(page,english?'de':'en');await expect(panel.getByLabel(english?'Gewicht für Vorlieben':'Weight for Preference',{exact:true})).toHaveValue('25');await expect(panel.getByLabel(english?'Optionales Suchbudget (1 bis 10.000)':'Optional search budget (1 to 10,000)',{exact:true})).toHaveValue('1');await setLanguage(page,language);
  async function compare(){const [response]=await Promise.all([page.waitForResponse(response=>response.request().method()==='POST'&&response.url().endsWith('/variants')),panel.getByRole('button',{name:english?'Compare alternatives':'Varianten vergleichen',exact:true}).click()]);expect(response.status()).toBe(200);return response.json();}
  const limited=await compare();expect(limited.search_complete).toBe(false);expect(limited.conflicts.some((conflict:{code:string})=>conflict.code==='SEARCH_LIMIT')).toBe(true);await expect(panel).toContainText(english?'0 combinations found':'0 Kombinationen gefunden');
  await budget.fill('2000');const full=await compare();expect(full.assignments_count).toBe(4);expect(full.alternatives).toHaveLength(3);await expect(panel.locator('.variant-card')).toHaveCount(3);await expect(panel).toContainText(english?'4 combinations found':'4 Kombinationen gefunden');
  const first=panel.locator('.variant-card').first();await expect(first).toContainText(english?'Score: 100 / 100':'Bewertung: 100 / 100');expect(full.alternatives.every((variant:{can_approve:boolean;validation_status:string})=>!variant.can_approve&&variant.validation_status==='unchecked')).toBe(true);
  await first.getByText(english?'Shopping comparison':'Einkaufsvergleich',{exact:true}).click();await expect(first).toContainText('600 → 300 g');await first.getByText(english?'Score and data coverage':'Bewertung und Datenabdeckung',{exact:true}).click();await expect(first).toContainText(english?'Unknown':'Unbekannt');
  // The actual week lock clones confirmed history. The search must pin the whole
  // production and clear previews generated against the previous plan revision.
  await page.locator('.meal-toggle').first().click();
  await page.locator('.planned-meal').first().getByRole('button',{name:english?'Lock Varianten-Beta':'Varianten-Beta festhalten',exact:true}).click();await expect(panel.locator('.variant-card')).toHaveCount(0);
  const locked=await compare();expect(locked.assignments_count).toBe(2);expect(locked.alternatives.every((variant:{meals:{recipe_version_id:string}[]})=>variant.meals[0].recipe_version_id===recipes.beta.version)).toBe(true);
  expect((await page.request.put(root+'/rounds/'+roundId+'/votes/'+recipes.beta.id,{headers,data:{choice:'no'}})).status()).toBe(200);const impossible=await compare();expect(impossible.alternatives).toEqual([]);expect(impossible.conflicts.some((conflict:{code:string})=>conflict.code==='LOCK_CONFLICT')).toBe(true);await expect(panel).toContainText(english?'No alternative was found':'wurde keine Variante gefunden');
  expect((await page.request.put(root+'/rounds/'+roundId+'/votes/'+recipes.beta.id,{headers,data:{choice:'yes'}})).status()).toBe(200);await compare();await expect(panel.locator('.variant-card')).toHaveCount(2);
  for(const width of [320,390]){await page.setViewportSize({width,height:width===320?568:844});expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);}
  await page.screenshot({path:info.outputPath('variants-'+language+'.png'),fullPage:true});await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'});expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);await panel.screenshot({path:info.outputPath('variants-dark-'+language+'.png')});
  await panel.locator('.variant-card').first().getByRole('button',{name:english?'Use as a draft':'Als Entwurf übernehmen',exact:true}).click();await expect(panel.locator('.variant-card')).toHaveCount(0);await expect(page.locator('.planned-meal').last().getByRole('heading',{name:/Varianten-Alpha/})).toBeVisible();await expect(page.locator('.planned-meal').first()).toContainText('Varianten-Beta');
  expect(await (await page.request.get(root+'/plans/'+original.id)).json()).toEqual(original);expect(await (await page.request.get(root+'/plans/'+original.id+'/shopping')).json()).toEqual(originalShopping);expect(await (await page.request.get(root+'/lots')).json()).toEqual([]);
 });
}

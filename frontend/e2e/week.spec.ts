import {test,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {openAs,setLanguage} from './session';

for(const language of ['de','en'] as const){
 test(`weekly portions, guest, shared production and confirmed draft isolation in ${language}`,async({page},testInfo)=>{
  const en=language==='en';
  const label={new:en?'Plan a new week':'Neue Woche planen',begin:en?'Week beginning (Monday)':'Wochenbeginn (Montag)',create:en?'Create weekly draft':'Wochenentwurf anlegen',add:en?'Add meal':'Mahlzeit hinzufügen',source:en?'Recipe or manual meal':'Rezept oder eigene Mahlzeit',recipe:en?'Select recipe':'Rezept auswählen',save:en?'Save meal':'Mahlzeit speichern',date:en?'Consumption date':'Tag der Mahlzeit',slot:en?'Meal':'Mahlzeit',confirm:en?'Confirm weekly plan':'Wochenplan bestätigen'};
  await page.setViewportSize({width:320,height:568});
  await openAs(page,'week-'+language,'#week');
  await expect(page.getByRole('heading',{name:'Woche',exact:true})).toBeVisible();
  if(en)await setLanguage(page,'en');
  await page.getByRole('button',{name:label.new,exact:true}).click();
  await page.getByLabel(label.begin,{exact:true}).fill('2027-01-04');
  await page.getByRole('button',{name:label.create,exact:true}).click();
  await page.getByRole('button',{name:label.add,exact:true}).click();
  await page.getByLabel(label.recipe,{exact:true}).selectOption({label:'Testgericht mit Linsen'});
  await page.getByRole('button',{name:en?'Add guest':'Gast hinzufügen',exact:true}).click();
  await page.getByLabel(en?'Guest label':'Gastbezeichnung',{exact:true}).fill('Besuch');
  const portions=page.getByLabel(en?'Servings for Besuch':'Portionen für Besuch',{exact:true});
  await portions.fill(en?'0.5':'0,5');
  await setLanguage(page,en?'de':'en');
  await expect(page.getByLabel(en?'Portionen für Besuch':'Servings for Besuch',{exact:true})).toHaveValue(en?'0,5':'0.5');
  await setLanguage(page,language);
  await expect(page.getByLabel(en?'Servings for Besuch':'Portionen für Besuch',{exact:true})).toHaveValue(en?'0.5':'0,5');
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  let conflict=true;
  await page.route('**/plans/*',route=>{
   if(route.request().method()==='PATCH'&&conflict){conflict=false;return route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({error:{code:'STALE_REVISION',params:{},message:'PRIVATE DIAGNOSTIC'}})});}
   return route.continue();
  });
  await page.getByRole('button',{name:label.save,exact:true}).click();
  await expect(page.getByRole('alert')).toHaveText(en?'The data has changed. Reload the current version before saving.':'Der Stand wurde inzwischen geändert. Lade die aktuelle Version, bevor du speicherst.');
  await expect(page.getByLabel(en?'Servings for Besuch':'Portionen für Besuch',{exact:true})).toHaveValue(en?'0.5':'0,5');
  await expect(page.getByText('PRIVATE DIAGNOSTIC')).toHaveCount(0);
  await page.getByRole('button',{name:label.save,exact:true}).click();
  await expect(page.locator('.planned-meal')).toHaveCount(1);
  await page.getByRole('button',{name:label.add,exact:true}).click();
  await page.getByLabel(label.date,{exact:true}).selectOption('2027-01-05');
  await page.getByLabel(label.slot,{exact:true}).selectOption('lunch');
  await page.getByLabel(label.source,{exact:true}).selectOption('existing');
  const picker=page.getByLabel(en?'Select cooking batch':'Kochmenge auswählen',{exact:true});
  await picker.selectOption({index:1});
  await page.getByRole('button',{name:label.save,exact:true}).click();
  await expect(page.locator('.planned-meal')).toHaveCount(2);
  await expect(page.locator('.production-summary')).toHaveCount(1);
  await expect(page.locator('.week-total')).toHaveText(en?'Planned: 2.5 servings for the week':'Geplant: 2,5 Portionen für die Woche');
  await expect(page.locator('.production-summary')).toContainText(en?'Scale: 0.625 based on 4 servings':'Skalierung: 0,625 auf Basis von 4 Portionen');
  for(const viewport of [{width:320,height:568},{width:390,height:844}]){
   await page.setViewportSize(viewport);expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
  }
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await page.screenshot({path:testInfo.outputPath(`week-${language}.png`),fullPage:true});
  const firstDay=page.locator('[data-day="2027-01-04"]');
  const movedDay=page.locator('[data-day="2027-01-06"]');
  await firstDay.locator('.grip').click();
  await page.getByRole('dialog').getByRole('button',{name:/6 Jan|06.01/}).click();
  await expect(movedDay.locator('.planned-meal')).toHaveCount(1);
  await page.getByRole('button',{name:en?'Undo':'Rückgängig',exact:true}).click();
  await expect(firstDay.locator('.planned-meal')).toHaveCount(1);
  await firstDay.locator('.grip').dragTo(movedDay);
  await expect(movedDay.locator('.planned-meal')).toHaveCount(1);
  await movedDay.locator('.grip').hover();
  await expect(page.locator('.lifting')).toHaveCount(0);
  await page.locator('.move-notice button').click();
  await expect(firstDay.locator('.planned-meal')).toHaveCount(1);
  await page.getByRole('button',{name:label.confirm,exact:true}).click();
  await expect(page.locator('.weekly-plan > h3')).toContainText(en?'Confirmed':'Bestätigt');
  await page.reload();
  await expect(page.locator('.planned-meal')).toHaveCount(2);
  await page.locator('.meal-toggle').first().click();
  await page.locator('.planned-meal').first().getByRole('button',{name:en?'Lock Testgericht mit Linsen':'Testgericht mit Linsen festhalten',exact:true}).click();
  await expect(page.locator('.weekly-plan > h3')).toContainText(en?'Draft':'Entwurf');
  await expect(page.locator('.planned-meal').first().getByText(en?'Locked':'Festgehalten',{exact:true})).toBeVisible();
  const me=await (await page.request.get('/api/v1/me')).json();const hh=me.households[0].id;
  const plans=await (await page.request.get(`/api/v1/households/${hh}/plans`)).json();
  expect(plans.filter((plan:{state:string})=>plan.state==='confirmed')).toHaveLength(1);
  expect(plans.filter((plan:{state:string})=>plan.state==='draft')).toHaveLength(1);
  const original=await (await page.request.get(`/api/v1/households/${hh}/plans/${plans.find((plan:{state:string})=>plan.state==='confirmed').id}`)).json();
  expect(original.meals.every((meal:{locked:boolean})=>!meal.locked)).toBe(true);
  await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'});
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await page.screenshot({path:testInfo.outputPath(`week-dark-${language}.png`),fullPage:true});
 });
}

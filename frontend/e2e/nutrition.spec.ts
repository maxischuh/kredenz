import {test,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {openAs,setLanguage} from './session';

for(const language of ['de','en'] as const){
 test(`confirmed ingredients, locale drafts and consistent personal nutrition in ${language}`,async({page},testInfo)=>{
  const en=language==='en';
  await page.setViewportSize({width:320,height:568});await openAs(page,'nutrition-'+language);
  await page.getByRole('button',{name:/Nährwert-Testgericht/}).click();
  if(en)await setLanguage(page,'en');
  await page.locator('.nutrition-editor > summary').click();
  await expect(page.locator('.ingredient-mapping')).toHaveCount(2);
  for(const [index,name,mass] of [[0,'Alpha','200'],[1,'Beta','100']] as const){
   const mapping=page.locator('.ingredient-mapping').nth(index);await mapping.locator('summary').click();
   await mapping.getByLabel(en?'Search foods (German or English)':'Lebensmittel suchen (deutsch oder englisch)',{exact:true}).fill(name);
   await mapping.getByRole('button',{name:en?'Search':'Suchen',exact:true}).click();
   await mapping.getByLabel(en?'Select food':'Lebensmittel auswählen',{exact:true}).selectOption({label:en?'Synthetic ingredient '+name:'Testzutat '+name});
   await mapping.getByLabel(en?'Food state':'Zustand der Zutat',{exact:true}).selectOption('raw');
   const amountLabel=en?'Edible mass for the whole recipe in g':'Essbare Menge für das gesamte Rezept in g';
   if(index===0){
    await mapping.getByLabel(amountLabel,{exact:true}).fill(en?'200.0001':'200,0001');
    await setLanguage(page,en?'de':'en');
    await expect(mapping.getByLabel(en?'Essbare Menge für das gesamte Rezept in g':'Edible mass for the whole recipe in g',{exact:true})).toHaveValue(en?'200,0001':'200.0001');
    await setLanguage(page,language);
   }
   await mapping.getByLabel(amountLabel,{exact:true}).fill(mass);
   await mapping.getByLabel(en?'The source, state and edible mass match this ingredient line':'Quelle, Zustand und essbare Menge stimmen mit dieser Zutatenzeile überein',{exact:true}).check();
   await mapping.getByRole('button',{name:en?'Save mapping':'Zuordnung speichern',exact:true}).click();
   await expect(page.locator('.ingredient-mapping').nth(index).locator('summary')).toContainText(en?'Confirmed':'Bestätigt');
  }
  const custom=page.locator('.ingredient-mapping').first();await custom.locator('summary').click();
  await custom.getByLabel(en?'Ingredient source':'Quelle der Zutat',{exact:true}).selectOption('custom');
  await custom.getByLabel(en?'Source or product label':'Quelle oder Produktbezeichnung',{exact:true}).fill('Synthetisches Produktetikett');
  await custom.getByLabel('Protein (g)',{exact:true}).fill(en?'10.00000001':'10,00000001');
  await setLanguage(page,en?'de':'en');
  await expect(custom.getByLabel('Protein (g)',{exact:true})).toHaveValue(en?'10,00000001':'10.00000001');
  await setLanguage(page,language);
  await custom.getByLabel('Protein (g)',{exact:true}).fill('10');
  await custom.getByLabel(en?'The source, state and edible mass match this ingredient line':'Quelle, Zustand und essbare Menge stimmen mit dieser Zutatenzeile überein',{exact:true}).check();
  await custom.getByRole('button',{name:en?'Save mapping':'Zuordnung speichern',exact:true}).click();
  await expect(custom.locator('summary')).toContainText(en?'Confirmed':'Bestätigt');
  const summary=page.locator('.recipe-detail > .nutrition-summary');
  await expect(summary.getByTestId('protein-score')).toContainText(en?'1.00':'1,00');
  await expect(summary).toContainText('250 kcal');await expect(summary).toContainText('25 g');
  await expect(page.getByText('200 g Testzutat Alpha',{exact:true})).toBeVisible();
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  for(const size of [{width:320,height:568},{width:390,height:844}]){await page.setViewportSize(size);expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);}
  await page.screenshot({path:testInfo.outputPath(`nutrition-${language}.png`),fullPage:true});
  await page.getByRole('button',{name:en?'Back to library':'Zur Bibliothek',exact:true}).click();
  await expect(page.locator('.recipe-card').getByTestId('protein-ratio')).toContainText(en?'1.00':'1,00');
  await page.getByRole('link',{name:en?'Week':'Woche',exact:true}).click();
  await page.getByRole('button',{name:en?'Plan a new week':'Neue Woche planen',exact:true}).click();
  await page.getByLabel(en?'Week beginning (Monday)':'Wochenbeginn (Montag)',{exact:true}).fill('2027-01-04');
  await page.getByRole('button',{name:en?'Create weekly draft':'Wochenentwurf anlegen',exact:true}).click();
  await page.getByRole('button',{name:en?'Add meal':'Mahlzeit hinzufügen',exact:true}).click();
  await page.getByLabel(en?'Select recipe':'Rezept auswählen',{exact:true}).selectOption({label:'Nährwert-Testgericht'});
  await page.getByRole('button',{name:en?'Save meal':'Mahlzeit speichern',exact:true}).click();
  await page.locator('.personal-nutrition > summary').click();
  await expect(page.locator('.personal-nutrition > .nutrition-summary').getByTestId('protein-score')).toContainText(en?'1.00':'1,00');
  await expect(page.locator('.personal-nutrition > .nutrition-summary')).toContainText('250 kcal');
  await page.getByText(en?'My optional daily targets':'Meine optionalen Tagesziele',{exact:true}).click();
  const target=page.locator('.personal-nutrition form');
  await target.getByLabel(en?'Protein (g)':'Protein (g)',{exact:true}).fill(en?'80.5':'80,5');
  await setLanguage(page,en?'de':'en');
  await expect(target.getByLabel('Protein (g)',{exact:true})).toHaveValue(en?'80,5':'80.5');
  await setLanguage(page,language);
  const share=target.getByLabel(en?'Share my targets with the variant search':'Meine Ziele für die Variantensuche freigeben',{exact:true});
  await expect(share).not.toBeChecked();await share.check();
  const response=page.waitForResponse(value=>value.url().endsWith('/nutrition-targets/me')&&value.request().method()==='PATCH');
  await target.getByRole('button',{name:en?'Save personal targets':'Persönliche Ziele speichern',exact:true}).click();
  expect((await response).status()).toBe(200);
  const me=await (await page.request.get('/api/v1/me')).json();const saved=await (await page.request.get(`/api/v1/households/${me.households[0].id}/nutrition-targets/me`)).json();expect(saved.protein_g).toBe('80.5');expect(saved.share_with_planner).toBe(true);
  await expect(share).toBeChecked();await share.uncheck();
  const [withdrawn]=await Promise.all([page.waitForResponse(value=>value.url().endsWith('/nutrition-targets/me')&&value.request().method()==='PATCH'),target.getByRole('button',{name:en?'Save personal targets':'Persönliche Ziele speichern',exact:true}).click()]);
  expect(withdrawn.status()).toBe(200);expect((await withdrawn.json()).share_with_planner).toBe(false);await expect(share).not.toBeChecked();
  await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'});
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await page.screenshot({path:testInfo.outputPath(`nutrition-week-dark-${language}.png`),fullPage:true});
 });
}

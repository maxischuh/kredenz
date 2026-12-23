import {test,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {openAs,setLanguage} from './session';

for(const language of ['de','en'] as const){
 test(`a recipe from a pasted web address in ${language}`,async({page},testInfo)=>{
  const english=language==='en';
  await page.setViewportSize({width:320,height:640});
  await openAs(page,'web-'+language);
  await expect(page.getByRole('heading',{name:'Bibliothek',exact:true})).toBeVisible();
  if(english)await setLanguage(page,'en');
  await page.locator('.import-panel > summary').click();
  const address=page.getByLabel(english?'Web address of the recipe':'Webadresse des Rezepts',{exact:true});
  const add=page.getByRole('button',{name:english?'Add recipe':'Rezept übernehmen',exact:true});
  await expect(add).toBeDisabled();
  await address.fill('recipes.example/overview');await add.click();
  await expect(page.getByRole('alert')).toContainText(english?'No readable recipe was found on this page.':'Auf dieser Seite wurde kein lesbares Rezept gefunden.');
  await expect(address).toHaveValue('recipes.example/overview');
  let release:()=>void=()=>{};const gate=new Promise<void>(resolve=>{release=resolve;});
  await page.route('**/imports/url',async route=>{await gate;await route.continue();},{times:1});
  await address.fill('recipes.example/linsen');await address.press('Enter');
  await expect(page.getByText(english?'Reading the page …':'Seite wird gelesen …',{exact:true})).toBeVisible();await expect(add).toBeDisabled();
  release();
  await expect(page.getByText(english?'“Linsen aus dem Netz” is now in your library.':'„Linsen aus dem Netz“ ist jetzt in eurer Bibliothek.',{exact:true})).toBeVisible();
  await expect(page.getByText(english?'The serving yield needs review.':'Die Portionsausbeute muss geprüft werden.',{exact:true})).toBeVisible();
  await expect(page.locator('.recipe-card')).toHaveCount(1);await expect(address).toHaveValue('');
  expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await page.screenshot({path:testInfo.outputPath(`web-import-${language}.png`)});
  await address.fill('https://www.recipes.example/linsen');await add.click();
  await expect(page.getByText(english?'“Linsen aus dem Netz” is already in your library.':'„Linsen aus dem Netz“ ist bereits in eurer Bibliothek.',{exact:true})).toBeVisible();
  await page.setViewportSize({width:1200,height:850});await page.screenshot({path:testInfo.outputPath(`web-import-wide-${language}.png`)});
  await page.getByRole('button',{name:english?'Open recipe':'Rezept öffnen',exact:true}).click();
  await expect(page.getByText('200 g rote Linsen',{exact:true})).toBeVisible();
  await expect(page.getByRole('img',{name:/Linsen aus dem Netz/})).toBeVisible();
  await page.locator('.source-information summary').click();
  await expect(page.getByRole('link',{name:'https://recipes.example/linsen',exact:true})).toBeVisible();
 });
}

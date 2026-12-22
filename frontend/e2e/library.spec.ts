import {test,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {execFileSync} from 'node:child_process';
import {mkdirSync} from 'node:fs';
import {dirname,resolve} from 'node:path';
import {openAs,setLanguage} from './session';

for(const language of ['de','en'] as const){
 test(`mobile library import, corrections, original content and accessibility in ${language}`,async({page},testInfo)=>{
  const english=language==='en';
  const label={import:english?'Import recipes':'Rezepte importieren',start:english?'Start import':'Import starten',complete:english?'Import complete':'Import abgeschlossen',open:/Testgericht mit Linsen/,yield:english?'Serving yield':'Portionsausbeute',save:english?'Save serving yield':'Portionszahl speichern',back:english?'Back to library':'Zur Bibliothek'};
  const errors:string[]=[];page.on('pageerror',error=>errors.push(error.message));
  await page.setViewportSize({width:320,height:568});
  let firstList=true;
  await page.route('**/recipes',route=>{
   if(route.request().method()==='GET' && firstList){firstList=false;return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:{code:'DATABASE_UNAVAILABLE',message:'PRIVATE SERVER DIAGNOSTIC',params:{}}})});}
   return route.continue();
  });
  await openAs(page,'library-'+language);
  await expect(page.getByRole('heading',{name:'Bibliothek',exact:true})).toBeVisible();
  if(english){await setLanguage(page,'en');await expect(page.getByRole('heading',{name:'Library',exact:true})).toBeVisible();}
  await expect(page.getByRole('alert')).toContainText(english?'The database is currently unavailable.':'Die Datenbank ist derzeit nicht erreichbar.');
  await expect(page.getByText('PRIVATE SERVER DIAGNOSTIC')).toHaveCount(0);
  await page.getByRole('button',{name:english?'Retry':'Erneut versuchen',exact:true}).click();
  await expect(page.getByRole('heading',{name:english?'Your collection starts here':'Hier beginnt eure Sammlung'})).toBeVisible();
  await page.locator('.import-panel > summary').click();
  const zipPath=testInfo.outputPath('mixed.melarecipes');mkdirSync(dirname(zipPath),{recursive:true});
  execFileSync(resolve('../backend/.venv/bin/python'),['-c',"import sys,zipfile; z=zipfile.ZipFile(sys.argv[2],'w',compression=zipfile.ZIP_DEFLATED); z.write(sys.argv[1],'valid.melarecipe'); z.writestr('broken.melarecipe','{broken'); z.close()",resolve('../tests/fixtures/example.melarecipe'),zipPath]);
  const unsafePath=testInfo.outputPath('unsafe.melarecipes');
  execFileSync(resolve('../backend/.venv/bin/python'),['-c',"import sys,zipfile; z=zipfile.ZipFile(sys.argv[2],'w'); z.write(sys.argv[1],'../escape.melarecipe'); z.close()",resolve('../tests/fixtures/example.melarecipe'),unsafePath]);
  await page.locator('input[type=file]').setInputFiles(unsafePath);
  await page.getByRole('button',{name:label.start,exact:true}).click();
  await expect(page.getByRole('alert')).toHaveText(english?'The archive contains unsafe paths or links.':'Das Archiv enthält unsichere Dateipfade oder Verknüpfungen.');
  await expect(page.locator('.recipe-card')).toHaveCount(0);
  await page.locator('input[type=file]').setInputFiles(zipPath);
  let releaseUpload:()=>void=()=>{};
  const uploadGate=new Promise<void>(resolve=>{releaseUpload=resolve;});
  await page.route('**/imports',async route=>{await uploadGate;await route.continue();},{times:1});
  await page.getByRole('button',{name:label.start,exact:true}).click();
  await expect(page.getByRole('progressbar',{name:english?'Upload progress':'Uploadfortschritt',exact:true})).toBeVisible();
  releaseUpload();
  await expect(page.getByRole('heading',{name:label.complete,exact:true})).toBeVisible();
  await expect(page.getByTestId('import-created')).toHaveText('1');await expect(page.getByTestId('import-failed')).toHaveText('1');
  await expect(page.getByText(english?'No photo available':'Kein Foto vorhanden',{exact:true})).toBeVisible();
  await expect(page.locator('.protein-band')).toHaveCount(0);
  await page.reload();
  await page.getByRole('button',{name:label.open}).click();
  await expect(page.getByText('200 g rote Linsen',{exact:true})).toBeVisible();
  const detailUrl=page.url();
  await page.reload();
  await expect(page.getByText('200 g rote Linsen',{exact:true})).toBeVisible();
  await page.goBack();
  await expect(page.locator('.recipe-card')).toHaveCount(1);
  await page.goForward();
  await expect(page).toHaveURL(detailUrl);
  await expect(page.getByText('Linsen abspülen.',{exact:true})).toBeVisible();
  await page.locator('.yield summary').click();
  const input=page.getByLabel(label.yield,{exact:true});await input.fill(english?'6.5':'6,5');
  await page.getByRole('button',{name:label.save,exact:true}).click();
  await expect(page.getByRole('button',{name:label.save,exact:true})).toBeEnabled();
  await page.getByRole('button',{name:label.back,exact:true}).click();
  await page.locator('.import-panel > summary').click();
  await page.locator('input[type=file]').setInputFiles(resolve('../tests/fixtures/example.melarecipe'));
  await page.getByRole('button',{name:label.start,exact:true}).click();
  await expect(page.getByTestId('import-unchanged')).toHaveText('1');
  await page.getByRole('button',{name:label.open}).click();
  await expect(page.getByLabel(label.yield,{exact:true})).toHaveValue(english?'6.5':'6,5');
  // Changing presentation mid-form preserves the numerical draft, not a rounded copy.
  if(!await page.locator('.yield[open]').count())await page.locator('.yield summary').click();
  await page.getByLabel(label.yield,{exact:true}).fill(english?'1.0001':'1,0001');
  await setLanguage(page,english?'de':'en');
  await expect(page.getByLabel(english?'Portionsausbeute':'Serving yield',{exact:true})).toHaveValue(english?'1,0001':'1.0001');
  await setLanguage(page,language);
  await expect(page.getByLabel(label.yield,{exact:true})).toHaveValue(english?'1.0001':'1,0001');
  await page.getByRole('button',{name:label.back,exact:true}).click();
  await expect(page.locator('.recipe-card')).toHaveCount(1);
  for(const viewport of [{width:320,height:568},{width:390,height:844}]){
   await page.setViewportSize(viewport);
   expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
  }
  await page.screenshot({path:testInfo.outputPath(`library-${language}.png`),fullPage:true});
  const accessible=await new AxeBuilder({page}).analyze();expect(accessible.violations).toEqual([]);
  await page.getByRole('button',{name:label.open}).click();
  await expect(page.getByRole('heading',{name:'Testgericht mit Linsen',exact:true})).toBeVisible();
  await page.screenshot({path:testInfo.outputPath(`detail-${language}.png`),fullPage:true});
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'});
  await page.setViewportSize({width:320,height:568});
  expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await page.screenshot({path:testInfo.outputPath(`detail-dark-${language}.png`),fullPage:true});
  await page.getByRole('button',{name:label.back,exact:true}).click();
  await page.locator('.import-panel > summary').click();
  const photoPath=testInfo.outputPath('photo.melarecipe');
  execFileSync(resolve('../backend/.venv/bin/python'),['-c',"import sys,json,base64; from io import BytesIO; from PIL import Image; raw=json.load(open(sys.argv[1])); raw.update(id='photo-recipe',title='Fotorezept',nutrition='Pro Portion: 580 kcal, 42 g Protein, 14 g Ballaststoffe'); image=BytesIO(); Image.new('RGB',(640,480),'#94ae83').save(image,format='PNG'); raw['images']=[base64.b64encode(image.getvalue()).decode()]; json.dump(raw,open(sys.argv[2],'w'))",resolve('../tests/fixtures/example.melarecipe'),photoPath]);
  await page.locator('input[type=file]').setInputFiles(photoPath);
  await page.getByRole('button',{name:label.start,exact:true}).click();
  await expect(page.getByTestId('import-created')).toHaveText('1');
  await expect(page.locator('.recipe-card').getByTestId('protein-ratio').filter({hasText:english?'0.72':'0,72'})).toHaveCount(1);
  await expect(page.locator('.recipe-card').getByTestId('protein-ratio').and(page.locator('.band-good'))).toHaveCount(1);
  await page.getByRole('button',{name:/Fotorezept/}).click();
  // The ratio stands beside time and energy in its band color, on the recipe and on its card.
  const facts=page.locator('.recipe-detail .fact');await expect(facts).toHaveCount(3);
  await expect(facts.nth(1)).toContainText('580 kcal');await expect(facts.nth(2)).toContainText(english?'0.72':'0,72');
  await expect(facts.nth(2)).toHaveClass(/band-good/);
  const boxes=await facts.evaluateAll(items=>items.map(item=>{const box=item.getBoundingClientRect();return [box.top,box.height,Math.round(box.width)].join();}));
  expect(new Set(boxes).size).toBe(1);
  const photo=page.getByRole('img',{name:english?'Photo of Fotorezept':'Foto von Fotorezept',exact:true});
  await expect(photo).toBeVisible();
  await expect.poll(()=>photo.evaluate(image=>(image as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await page.screenshot({path:testInfo.outputPath(`photo-dark-${language}.png`),fullPage:true});
  expect(errors).toEqual([]);
 });
}

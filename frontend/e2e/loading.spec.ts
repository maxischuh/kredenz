import {test,expect} from '@playwright/test';

import {openAs,setLanguage} from './session';

for(const language of ['de','en'] as const){
 const en=language==='en';

test('hidden shopping keeps only the list synchronized and loads its setup on the first visit in '+language,async({page})=>{
 test.setTimeout(60_000);
 const paths:string[]=[];page.on('request',request=>{const url=new URL(request.url());if(request.method()==='GET')paths.push(url.pathname.replace(/^.*\/households\/[^/]+/,'')+url.search);});
 const count=(path:string)=>paths.filter(value=>value===path).length;
 await openAs(page,'loading-'+language);await setLanguage(page,language);await page.getByRole('link',{name:en?'Library':'Bibliothek',exact:true}).click();
 // The periodic synchronization runs every ten seconds, also while shopping is hidden.
 const before=count('/plans');await expect.poll(()=>count('/plans'),{timeout:25_000}).toBeGreaterThan(before+1);
 for(const path of ['/stores','/components','/recipes?limit=100'])expect(count(path),path).toBe(0);
 // Preparing for a lost connection reads these once in the background, never with every synchronization.
 const prepared=Object.fromEntries(['/lots','/productions'].map(path=>[path,count(path)]));for(const [path,times] of Object.entries(prepared))expect(times,path).toBeLessThanOrEqual(1);
 await page.getByRole('link',{name:en?'Shopping':'Einkauf',exact:true}).click();
 for(const path of ['/stores','/components'])await expect.poll(()=>count(path),path).toBeGreaterThan(0);
 for(const [path,times] of Object.entries(prepared))await expect.poll(()=>count(path),path).toBeGreaterThan(times);
 expect(count('/recipes?limit=100')).toBe(0);
 await page.locator('.tools-toggle').click();
 await page.getByRole('button',{name:en?'Review ingredients':'Zutaten zuordnen',exact:true}).click();
 await expect(page.getByLabel(en?'Recipe to review':'Rezept für die Zuordnung',{exact:true})).toBeVisible();await expect.poll(()=>count('/recipes?limit=100')).toBe(1);
});

test('the week is usable before the recipe choices arrive in '+language,async({page})=>{
 await openAs(page,'loading-'+language);await setLanguage(page,language);let release=()=>{};const held=new Promise<void>(resolve=>{release=resolve;});
 await page.route('**/recipes?limit=100',async route=>{await held;await route.continue();});
 await page.getByRole('link',{name:en?'Week':'Woche',exact:true}).click();
 await expect(page.getByRole('button',{name:en?'Plan a new week':'Neue Woche planen',exact:true})).toBeVisible();
 const arrived=page.waitForResponse('**/recipes?limit=100');release();await arrived;
});

}

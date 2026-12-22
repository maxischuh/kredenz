import {test,expect} from '@playwright/test';
import {openAs,setLanguage} from './session';

// A home network address such as http://192.168.1.10:8080 is not a secure context, unlike 127.0.0.1.
const origin='http://kredenz-home.test:4174';
test.use({launchOptions:{args:['--host-resolver-rules=MAP kredenz-home.test 127.0.0.1']}});

for(const language of ['de','en'] as const){
 test(`plans meals and checks shopping over plain HTTP on the home network in ${language}`,async({page})=>{
  const en=language==='en';
  await openAs(page,'lan-'+language,'#week',origin);
  expect(await page.evaluate(()=>({secure:isSecureContext,uuid:typeof crypto.randomUUID}))).toEqual({secure:false,uuid:'undefined'});
  if(en)await setLanguage(page,'en');
  await page.getByRole('button',{name:en?'Plan a new week':'Neue Woche planen',exact:true}).click();
  await page.getByLabel(en?'Week beginning (Monday)':'Wochenbeginn (Montag)',{exact:true}).fill('2027-01-04');
  await page.getByRole('button',{name:en?'Create weekly draft':'Wochenentwurf anlegen',exact:true}).click();
  await page.getByRole('button',{name:en?'Add meal':'Mahlzeit hinzufügen',exact:true}).click();
  await page.getByLabel(en?'Select recipe':'Rezept auswählen',{exact:true}).selectOption({label:'Testgericht mit Linsen'});
  await page.getByRole('button',{name:en?'Save meal':'Mahlzeit speichern',exact:true}).click();
  await expect(page.locator('.planned-meal')).toHaveCount(1);
  await page.getByRole('button',{name:en?'Confirm weekly plan':'Wochenplan bestätigen',exact:true}).click();
  await expect(page.getByRole('button',{name:en?'Confirm weekly plan':'Wochenplan bestätigen',exact:true})).toHaveCount(0);
  const item=await page.evaluate(async()=>{
   const me=await (await fetch('/api/v1/me')).json(),root='/api/v1/households/'+me.households[0].id;
   const post=async(path:string,body:unknown)=>{const response=await fetch(root+path,{method:'POST',headers:{'content-type':'application/json','x-csrf-token':me.csrf_token},body:JSON.stringify(body)});if(!response.ok)throw new Error(path+' '+response.status);return response.json();};
   const plan=(await (await fetch(root+'/plans')).json())[0];
   await post(`/plans/${plan.id}/shopping/recalculate`,{expected_revision:plan.revision,expected_list_revision:0});
   return (await post('/shopping-items/manual',{label:'Synthetischer Eintrag',quantity:'1',unit:'count'})).id as string;
  });
  await page.getByRole('link',{name:en?'Shopping':'Einkauf',exact:true}).click();
  const box=page.locator(`[data-item-id="${item}"]`).getByRole('checkbox');
  const [saved]=await Promise.all([page.waitForResponse(response=>response.request().method()==='PATCH'&&response.url().endsWith('/shopping-items/'+item)),box.check()]);
  expect(saved.status()).toBe(200);
  await expect(box).toBeChecked();
 });
}

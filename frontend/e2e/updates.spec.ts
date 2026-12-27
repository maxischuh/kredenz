import {test,expect} from '@playwright/test';
import {fits,violations} from './session';

// GitHub and the updater are answered here: a test must neither ask the internet nor start an update.
for(const language of ['de','en'] as const){
 test(`administration installs an update and shows a failed one in ${language}`,async({page},info)=>{
  const say=(de:string,en:string)=>language==='en'?en:de;const button=(de:string,en:string)=>page.getByRole('button',{name:say(de,en),exact:true});
  let state={version:'1.0.0',state:'idle' as string|null,output:''},away=false;let started=0;
  await page.route('**/api/v1/admin/updates',route=>{
    if(route.request().method()==='POST'){started++;state={...state,state:'running'};return route.fulfill({status:202,json:state});}
    return away?route.abort():route.fulfill({json:state});
  });
  await page.route('**/api/v1/admin/updates/newest',route=>route.fulfill({json:{version:'1.0.0',newest:'1.1.0',page:'https://example.invalid/v1.1.0'}}));
  await page.setViewportSize({width:320,height:800});await page.goto('/');
  await page.getByLabel(/^(Sprache|Language)$/).selectOption(language);await page.goto('/#admin');
  const section=page.locator('.admin-updates');const look=async(name:string)=>{
    for(const [width,colorScheme] of [[320,'light'],[393,'dark'],[1200,'light']] as const){
      await page.setViewportSize({width,height:800});await page.emulateMedia({colorScheme});expect(await fits(page)).toBe(true);
      await section.scrollIntoViewIfNeeded();await section.screenshot({path:info.outputPath(`${name}-${width}-${language}.png`)});
    }
    // One scan per state: it takes seconds, and the German run looks at the dark colors.
    await page.emulateMedia({colorScheme:language==='de'?'dark':'light'});expect(await violations(page)).toEqual([]);
  };
  await expect(section.getByRole('status')).toHaveText(say('Version 1.0.0 ist installiert.','Version 1.0.0 is installed.'));await look('installed');
  await button('Nach Updates suchen','Check for updates').click();
  await expect(section.getByRole('link',{name:say('Was ist neu?','What’s new'),exact:true})).toHaveAttribute('href','https://example.invalid/v1.1.0');await look('available');
  await button('Jetzt aktualisieren','Update now').click();
  await expect(section.getByRole('status')).toContainText(say('Das Update läuft','The update is running'));await look('running');
  away=true;await page.waitForTimeout(3500);await expect(section.getByRole('alert')).toHaveCount(0);
  away=false;state={version:'1.0.0',state:'failed',output:'Could not download Kredenz 1.1.0. Nothing was changed.'};
  await expect(section.getByRole('alert')).toBeVisible({timeout:8000});await section.locator('summary').click();await page.waitForTimeout(300);await look('failed');
  await button('Nach Updates suchen','Check for updates').click();await button('Jetzt aktualisieren','Update now').click();
  state={version:'1.1.0',state:'idle',output:''};
  await expect(button('Neue Version öffnen','Open the new version')).toBeVisible({timeout:8000});await look('done');
  expect(started).toBe(2);

  // Without the updater the page explains the way over the command line.
  state={version:'1.0.0',state:null,output:''};await button('Neue Version öffnen','Open the new version').click();
  await button('Nach Updates suchen','Check for updates').click();
  await expect(section).toContainText('./update.sh');await expect(button('Jetzt aktualisieren','Update now')).toHaveCount(0);await look('manual');
 });
}

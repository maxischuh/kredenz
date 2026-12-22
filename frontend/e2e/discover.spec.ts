import {test,expect,type Page} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {openAs,setLanguage} from './session';

async function login(page:Page,login:string) {
  await openAs(page,login,'#discover');
}
for(const language of ['de','en'] as const){
 test(`private group voting, swipe alternative, undo and immutable history in ${language}`,async({page,browser},testInfo)=>{
  const en=language==='en';
  const labels={start:en?'Start a new round':'Neue Runde starten',week:en?'Week beginning (Monday)':'Wochenbeginn (Montag)',undo:en?'Undo last vote':'Letzte Stimme zurücknehmen',refresh:en?'Refresh':'Aktualisieren',close:en?'Close round':'Runde abschließen'};
  await page.setViewportSize({width:320,height:568});
  await login(page,'discover-'+language);
  await expect(page.getByRole('heading',{name:'Entdecken',exact:true})).toBeVisible();
  if(en)await setLanguage(page,'en');
  await page.getByRole('button',{name:labels.start,exact:true}).click();
  await page.getByLabel(labels.week,{exact:true}).fill('2027-01-04');
  await page.getByRole('button',{name:labels.start,exact:true}).click();
  const card=page.locator('.discovery-card');await expect(card).toBeVisible();
  for(const viewport of [{width:320,height:568},{width:390,height:844}]){
   await page.setViewportSize(viewport);
   await expect(page.locator('.vote-actions')).toBeInViewport({ratio:1});
   expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
  }
  await expect(page.getByRole('button',{name:en?'Yes':'Ja',exact:true})).toBeEnabled();
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await page.screenshot({path:testInfo.outputPath(`discovery-${language}.png`),fullPage:true});
  // iOS colors the status bar like the page background, which must continue the dark photo.
  const backdrop=()=>page.evaluate(()=>getComputedStyle(document.documentElement).backgroundColor);
  expect(await backdrop()).toBe('rgb(31, 11, 5)');
  await card.click();
  await expect(page.getByText('200 g rote Linsen',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:en?'Close':'Schließen',exact:true}).click();
  await card.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await card.click();
  const handle=page.locator('.sheet .handle');
  await handle.hover();
  const start=(await handle.boundingBox())!;
  await page.mouse.down();
  await page.mouse.move(start.x+start.width/2,start.y+115,{steps:10});
  await page.mouse.up();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await card.scrollIntoViewIfNeeded();const box=await card.boundingBox();expect(box).not.toBeNull();
  await page.mouse.move(box!.x+box!.width*.7,box!.y+80);await page.mouse.down();await page.mouse.move(box!.x+box!.width*.2,box!.y+80,{steps:10});await page.mouse.up();
  await expect(page.getByText(en?'Your choice for Testgericht mit Linsen: Not this week':'Deine Wahl für Testgericht mit Linsen: Diese Woche nicht',{exact:true})).toBeVisible();
  await expect(page.getByText(en?'Waiting for the remaining votes':'Warten auf die übrigen Stimmen',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:labels.undo,exact:true}).click();
  await expect(card).toBeVisible();
  for(const [dx,dy,choice] of [[90,0,en?'Yes':'Ja'],[0,-80,en?'Favourite':'Favorit'],[0,90,en?'Maybe':'Vielleicht']] as const){
   await card.scrollIntoViewIfNeeded();const bounds=(await card.boundingBox())!;
   await page.mouse.move(bounds.x+bounds.width/2,bounds.y+130);await page.mouse.down();
   await page.mouse.move(bounds.x+bounds.width/2+dx,bounds.y+130+dy,{steps:10});await page.mouse.up();
   await expect(page.locator('.own-choices')).toContainText(choice);
   await page.getByRole('button',{name:labels.undo,exact:true}).click();await expect(card).toBeVisible();
  }
  await page.getByRole('button',{name:en?'Favourite':'Favorit',exact:true}).click();
  await expect(page.getByText(en?'Your choices are saved':'Deine Auswahl ist gespeichert',{exact:true})).toBeVisible();
  expect(await backdrop()).toBe('rgb(254, 242, 242)');
  const peerContext=await browser.newContext({baseURL:'http://127.0.0.1:4174',viewport:{width:320,height:568}});
  try {
   const peer=await peerContext.newPage();await login(peer,'discover-peer-'+language);
   await expect(peer.getByRole('heading',{name:'Discover',exact:true})).toBeVisible();
   await expect(peer.locator('.discovery-card')).toBeVisible();
   const me=await (await peer.request.get('/api/v1/me')).json();const hh=me.households[0].id;
   const rounds=await (await peer.request.get(`/api/v1/households/${hh}/rounds`)).json();const path=`/api/v1/households/${hh}/rounds/${rounds[0].id}`;
   const before=await (await peer.request.get(path)).json();expect(before.own_votes).toEqual({});
   const hidden=await (await peer.request.get(path+'/results')).json();expect(hidden.items[0].status).toBeNull();expect(hidden.items[0].score).toBeNull();
   await peer.getByRole('button',{name:'Yes',exact:true}).click();
   await expect(peer.getByText('Group match',{exact:true})).toBeVisible();
   await expect(peer.getByText('Match score: 90 out of 100',{exact:true})).toBeVisible();
   await page.getByRole('button',{name:labels.refresh,exact:true}).click();
   await expect(page.getByText(en?'Group match':'Gemeinsamer Treffer',{exact:true})).toBeVisible();
   await expect(page.getByText(en?'Match score: 90 out of 100':'Übereinstimmung: 90 von 100',{exact:true})).toBeVisible();
   await expect(page.locator('.round-results .cheer')).toBeInViewport();
   await page.reload();
   await expect(page.getByRole('button',{name:en?'Reconsider Testgericht mit Linsen':'Testgericht mit Linsen neu bewerten',exact:true})).toBeVisible();
   await page.getByRole('button',{name:labels.close,exact:true}).click();
   await expect(page.getByText(en?'This round is kept as an immutable record. Start another week for new votes.':'Diese Runde bleibt als unveränderlicher Rückblick erhalten. Für neue Stimmen starte eine andere Woche.',{exact:true})).toBeVisible();
   await expect(page.getByRole('button',{name:en?'Reconsider Testgericht mit Linsen':'Testgericht mit Linsen neu bewerten',exact:true})).toHaveCount(0);
   await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'});
   expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
   await page.screenshot({path:testInfo.outputPath(`results-dark-${language}.png`),fullPage:true});
   await page.getByRole('button',{name:labels.start,exact:true}).click();
   await page.getByLabel(labels.week,{exact:true}).fill('2027-01-11');
   await page.getByRole('button',{name:labels.start,exact:true}).click();
   await expect(page.locator('.discovery-card')).toBeVisible();
   await expect(page.locator('.own-choices li')).toHaveCount(0);
  }finally{await peerContext.close();}
 });
}

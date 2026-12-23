import {test,expect,type Page} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {openAs,setAmounts,setLanguage} from './session';

async function login(page:Page,login:string) {
  await openAs(page,login,'#discover');
}
for(const language of ['de','en'] as const){
 test(`private group voting, swipe alternative, undo and a week that needs no more votes in ${language}`,async({page,browser},testInfo)=>{
  const en=language==='en';
  const text=(de:string,english:string)=>en?english:de;const undoLabel=text('Letzte Stimme zurücknehmen','Undo last vote');
  await page.setViewportSize({width:320,height:568});
  await login(page,'discover-'+language);
  await expect(page.getByRole('heading',{name:'Entdecken',exact:true})).toBeVisible();
  if(en)await setLanguage(page,'en');
  await setAmounts(page,{mains:1,breakfasts:0,snacks:0,desserts:0});await page.reload();
  const next=page.getByRole('button',{name:new RegExp(text('^Nächste Woche','^Next week'))});await next.click();await expect(next).toHaveAttribute('aria-pressed','true');
  await expect(page.locator('.goals')).toHaveText(text('1 Hauptgericht','1 Main dish'));
  await page.getByRole('button',{name:text('Auswahl starten','Start choosing'),exact:true}).click();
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
  // The dish is out, so nobody else has to judge it and nobody learns why.
  await expect(page.getByRole('heading',{name:text('Noch nicht genug Treffer','Not enough matches yet'),exact:true})).toBeVisible();
  await expect(page.locator('.own-choices')).toContainText(text('Diese Woche nicht','Not this week'));
  await page.getByRole('button',{name:undoLabel,exact:true}).click();
  await expect(card).toBeVisible();
  for(const [dx,dy,choice] of [[90,0,en?'Yes':'Ja'],[0,-80,en?'Favourite':'Favorit'],[0,90,en?'Maybe':'Vielleicht']] as const){
   await card.scrollIntoViewIfNeeded();const bounds=(await card.boundingBox())!;
   await page.mouse.move(bounds.x+bounds.width/2,bounds.y+130);await page.mouse.down();
   await page.mouse.move(bounds.x+bounds.width/2+dx,bounds.y+130+dy,{steps:10});await page.mouse.up();
   await expect(page.locator('.own-choices')).toContainText(choice);
   await page.getByRole('button',{name:undoLabel,exact:true}).click();await expect(card).toBeVisible();
  }
  await page.getByRole('button',{name:en?'Favourite':'Favorit',exact:true}).click();
  await expect(page.getByText(en?'Your choices are saved':'Deine Auswahl ist gespeichert',{exact:true})).toBeVisible();
  await expect(page.getByText(text('Es wählt noch: ','Still choosing: ')+'discover-peer-'+language,{exact:true})).toBeVisible();
  expect(await backdrop()).toBe('rgb(254, 242, 242)');
  const peerContext=await browser.newContext({baseURL:'http://127.0.0.1:4174',viewport:{width:320,height:568}});
  try {
   const peer=await peerContext.newPage();await login(peer,'discover-peer-'+language);
   await peer.getByRole('button',{name:/^Next week/}).click();
   await expect(peer.getByRole('heading',{name:'Main dishes',exact:true})).toBeVisible();
   await expect(peer.locator('.discovery-card')).toBeVisible();
   const me=await (await peer.request.get('/api/v1/me')).json();const hh=me.households[0].id;
   const rounds=await (await peer.request.get(`/api/v1/households/${hh}/rounds`)).json();const path=`/api/v1/households/${hh}/rounds/${rounds[0].id}`;
   const before=await (await peer.request.get(path)).json();expect(before.own_choices).toEqual([]);expect(before.groups[0].found).toEqual([]);expect(JSON.stringify(before)).not.toContain('favorite"');
   const hidden=await (await peer.request.get(path+'/results')).json();expect(hidden.items[0].status).toBeNull();expect(hidden.items[0].score).toBeNull();
   await peer.getByRole('button',{name:'Yes',exact:true}).click();
   await expect(peer.getByRole('heading',{name:'It’s a match!',exact:true})).toBeVisible();
   await expect(peer.getByRole('region',{name:'Main dishes',exact:true})).toContainText('1 of 1');
   // Results arrive by themselves, here as soon as the page is looked at again.
   await page.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));
   await expect(page.getByRole('heading',{name:text('Das passt!','It’s a match!'),exact:true})).toBeInViewport();
   // Changing one's mind is possible until the week is confirmed.
   await page.locator('.own-choices > summary').click();
   const again=page.getByRole('button',{name:text('Testgericht mit Linsen neu bewerten','Reconsider Testgericht mit Linsen'),exact:true});await again.click();
   await expect(page.getByRole('dialog').getByRole('button',{name:text('Favorit','Favourite'),exact:true})).toHaveAttribute('aria-pressed','true');
   await page.getByRole('dialog').getByRole('button',{name:text('Ja','Yes'),exact:true}).click();await expect(page.getByRole('dialog')).toHaveCount(0);
   await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'});
   expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
   await page.screenshot({path:testInfo.outputPath(`results-dark-${language}.png`),fullPage:true});
   await page.getByRole('button',{name:text('Woche füllen','Fill the week'),exact:true}).click();await expect(page.locator('.weekly-plan')).toBeVisible();
   // From now on this week asks nothing of anyone.
   await page.locator('.main-navigation a').first().click();await next.click();
   await expect(page.getByRole('heading',{name:text('Die Woche steht','The week is set'),exact:true})).toBeVisible();await expect(card).toHaveCount(0);
   await peer.reload();await peer.getByRole('button',{name:/^Next week/}).click();await expect(peer.getByRole('heading',{name:'The week is set',exact:true})).toBeVisible();
   await peer.getByRole('button',{name:'Open weekly plan',exact:true}).click();await expect(peer.locator('.weekly-plan')).toBeVisible();
  }finally{await peerContext.close();}
 });
}

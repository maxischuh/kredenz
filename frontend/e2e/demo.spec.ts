import {test,expect,type Page} from '@playwright/test';
import {fits,violations} from './session';

// There is one demo per installation, so both languages take turns.
test.describe.configure({mode:'serial'});
const swipeAll=async(page:Page,choose:(card:number)=>string)=>{
  for(let card=0;await page.locator('.deck').isVisible();card++){
    const title=page.locator('.dish-title');const before=await title.textContent();
    await page.locator(`.vote-actions [data-choice=${choose(card)}]`).click();
    await expect.poll(async()=>await page.locator('.deck').count()===0||await title.textContent({timeout:500}).catch(()=>null)!==before).toBe(true);
    expect(card).toBeLessThan(80);
  }
};
for(const language of ['de','en'] as const){
 test(`one person tests the whole week with the demo and resets it in ${language}`,async({page},info)=>{
  const say=(de:string,en:string)=>language==='en'?en:de;const button=(de:string,en:string)=>page.getByRole('button',{name:say(de,en),exact:true});
  await page.setViewportSize({width:393,height:852});await page.goto('/');
  await page.getByLabel('Sprache',{exact:true}).selectOption(language);
  await expect(page.locator('.app-footer')).toHaveText(/^Version \d+\.\d+\.\d+ βBeta$/);
  await page.getByRole('link',{name:say('Verwaltung','Administration'),exact:true}).click();
  await button('Demo starten','Start demo').click();
  const amounts=page.getByRole('region',{name:say('Normale Woche: Demo-Haushalt','Normal week: Demo household'),exact:true});
  await expect(amounts.getByRole('status')).toHaveText('18–36');
  await amounts.getByLabel(say('Hauptgerichte kochen','Main dishes to cook'),{exact:true}).selectOption('3');
  await amounts.getByLabel(say('Beilagen','Side dishes'),{exact:true}).selectOption('1');
  await expect(amounts.getByRole('status')).toHaveText('14–28');
  for(const width of [320,393]){await page.setViewportSize({width,height:852});expect(await fits(page)).toBe(true);}
  for(const colorScheme of ['light','dark'] as const){await page.emulateMedia({colorScheme});expect(await violations(page)).toEqual([]);await page.screenshot({path:info.outputPath(`admin-${colorScheme}-${language}.png`),fullPage:true});}
  await page.emulateMedia({colorScheme:'light'});
  await amounts.scrollIntoViewIfNeeded();await page.screenshot({path:info.outputPath(`admin-demo-${language}.png`)});

  await page.getByRole('link',{name:say('Demo öffnen','Open demo'),exact:true}).click();
  await expect(page.locator('.recipe-count')).toHaveText(say('42 Rezepte','42 recipes'));
  await expect(page.locator('.app-footer')).toContainText(say('Demo-Haushalt','Demo household'));
  await page.locator('.main-navigation a').first().click();
  const next=page.getByRole('button',{name:new RegExp(say('^Nächste Woche','^Next week'))});await next.click();
  await button('Auswahl starten','Start choosing').click();
  await expect(page.locator('.discovery-card')).toBeVisible();expect(await violations(page)).toEqual([]);await page.screenshot({path:info.outputPath(`deck-${language}.png`)});
  await button('Optionen der Abstimmung','Voting options').click();
  // The second person is the demo partner, who answers as soon as the cards are done.
  await expect(page.getByRole('dialog').getByRole('checkbox')).toHaveCount(2);await page.waitForTimeout(400);
  expect(await violations(page)).toEqual([]);await page.screenshot({path:info.outputPath(`options-${language}.png`)});
  await button('Schließen','Close').click();
  await swipeAll(page,card=>card%4===3?'no':card%4===2?'maybe':'yes');
  await expect(page.locator('.week-state')).toBeVisible();
  await page.screenshot({path:info.outputPath(`result-${language}.png`)});
  expect(await violations(page)).toEqual([]);
  // Too few matches bring new cards, until the week is covered or the recipes run out.
  while(await button('Neue Karten zeigen','Show new cards').isVisible()){
    await button('Neue Karten zeigen','Show new cards').click();await expect(page.locator('.deck')).toBeVisible();
    await swipeAll(page,()=>'yes');await expect(page.locator('.week-state')).toBeVisible();
  }
  for(const [name,size,colorScheme] of [['phone',{width:393,height:852},'light'],['phone-dark',{width:393,height:852},'dark'],['desktop',{width:1200,height:900},'light']] as const){
    await page.setViewportSize(size);await page.emulateMedia({colorScheme});expect(await fits(page)).toBe(true);
    await page.screenshot({path:info.outputPath(`matches-${name}-${language}.png`)});
  }
  await page.setViewportSize({width:393,height:852});await page.emulateMedia({colorScheme:'light'});
  await page.getByRole('button',{name:new RegExp(say('^(Woche füllen|Mit diesen Gerichten füllen)$','^(Fill the week|Fill with these dishes)$'))}).click();
  await expect(page.locator('.weekly-plan')).toBeVisible();
  await page.locator('.main-navigation a').first().click();await next.click();
  await expect(page.getByRole('heading',{name:say('Die Woche steht','The week is set'),exact:true})).toBeVisible();
  await expect(page.locator('.app-footer')).toBeAttached();expect(await violations(page)).toEqual([]);await page.screenshot({path:info.outputPath(`set-${language}.png`)});

  // A reset keeps the person signed in and starts from the first day.
  await page.locator('.app-footer a').click();
  await button('Demo zurücksetzen','Reset demo').click();
  await expect(amounts.getByRole('status')).toHaveText('18–36');
  await page.locator('.main-navigation a').first().click();await next.click();
  await expect(button('Auswahl starten','Start choosing')).toBeVisible();
  await page.goto('/#admin');await button('Demo beenden','End demo').click();
  await expect(button('Demo starten','Start demo')).toBeVisible();
  if(language==='en')await expect(page.locator('html')).toHaveAttribute('lang','en');
 });
}

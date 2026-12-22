import {test,expect,type Page} from '@playwright/test';
import {openAs,setLanguage,violations} from './session';

// Playwright hides scrollbars by default, but they are what moves a centered page on a desktop.
test.use({launchOptions:{ignoreDefaultArgs:['--hide-scrollbars']}});

const horizontal=(page:Page)=>page.evaluate(()=>['.app-header','.workspace','.brand','.profile-link','.main-navigation'].map(selector=>{
  const box=document.querySelector(selector)!.getBoundingClientRect();return [selector,box.left,box.width].join(' ');}));

for(const language of ['de','en'] as const){
 test(`desktop views share one width and a header with the navigation in ${language}`,async({page})=>{
  const say=(de:string,en:string)=>language==='en'?en:de;
  await page.setViewportSize({width:1280,height:800});
  await openAs(page,'loading-'+language,'#discover');await setLanguage(page,language);
  const start=page.getByRole('button',{name:say('Neue Runde starten','Start a new round'),exact:true});
  await start.click();
  await page.getByLabel(say('Wochenbeginn (Montag)','Week beginning (Monday)'),{exact:true}).fill('2027-01-04');
  await start.click();
  await expect(page.locator('.discovery-card')).toBeVisible();
  await expect(page.locator('.vote-actions')).toBeInViewport({ratio:1});
  const expected=await horizontal(page);
  const tab=(de:string,en:string)=>page.locator('.main-navigation').getByRole('link',{name:say(de,en),exact:true});
  const same=async()=>{expect(await horizontal(page)).toEqual(expected);
    expect(await page.evaluate(()=>{const area=document.querySelector('.app-scroll')!;return area.scrollWidth<=area.clientWidth;})).toBe(true);};
  await page.locator('.discovery-card').click();await expect(page.getByRole('dialog')).toBeVisible();await same();
  await page.keyboard.press('Escape');await expect(page.getByRole('dialog')).toHaveCount(0);
  await tab('Woche','Week').click();await expect(page.locator('.week-view')).toBeVisible();await same();
  await tab('Einkauf','Shopping').click();await expect(page.locator('.shopping-view')).toBeVisible();await same();
  await tab('Bibliothek','Library').click();await expect(page.locator('.recipe-card').first()).toBeVisible();await same();
  await page.locator('.card-open').first().click();await expect(page.locator('.recipe-content')).toBeVisible();await same();
  // The header stays above the page while it scrolls, and the navigation lies within it.
  const scroller=page.locator('.app-scroll');
  await scroller.evaluate(element=>{element.scrollTop=300;});await expect.poll(()=>scroller.evaluate(element=>element.scrollTop)).toBeGreaterThan(100);
  const [header,brand,navigation,avatar]=await Promise.all(['.app-header','.brand','.main-navigation','.profile-link'].map(async selector=>(await page.locator(selector).boundingBox())!));
  expect(header.y).toBe(0);expect([navigation.y,navigation.height]).toEqual([header.y,header.height]);
  expect(navigation.x).toBeGreaterThan(brand.x+brand.width);expect(navigation.x+navigation.width).toBeLessThan(avatar.x);
  for(const colorScheme of ['light','dark'] as const){await page.emulateMedia({colorScheme});expect(await violations(page)).toEqual([]);}
  await page.locator('.profile-link').click();await expect(page.locator('.account')).toBeVisible();await same();
 });
}
test('a narrow desktop window has room for the navigation, a phone in landscape keeps the tab bar',async({page})=>{
  await page.setViewportSize({width:768,height:700});await openAs(page,'loading-de');
  const box=async(selector:string)=>(await page.locator(selector).boundingBox())!;
  const brand=await box('.brand'),navigation=await box('.main-navigation');
  expect(navigation.x).toBeGreaterThan(brand.x+brand.width);expect(navigation.x+navigation.width).toBeLessThan((await box('.profile-link')).x);
  await page.setViewportSize({width:844,height:390});
  const bar=await box('.main-navigation');expect([bar.x,bar.width,bar.y+bar.height]).toEqual([0,844,390]);
});

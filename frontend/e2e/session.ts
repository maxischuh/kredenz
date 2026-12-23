import {expect,type Page} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

/** Opens the personal link of a synthetic user. */
export async function openAs(page:Page,user:string,hash='#library',origin=''){
  await page.goto(`${origin}/?user=${user}${hash}`);
  await expect(page.locator('.main-navigation')).toBeVisible();
}
/** Switches the language in settings and returns to the previous view. */
export async function setLanguage(page:Page,language:string){
  const before=page.url();
  await page.locator('.profile-link').click();
  const select=page.locator('#ui-language');
  await select.selectOption(language);
  await expect(page.locator('html')).toHaveAttribute('lang',language);
  await expect(select).toBeEnabled();
  if(page.url()!==before)await page.goBack();
}
/** Kredenz has no skip links. axe takes hash routes below the fold for some, because the page scrolls inside .app-scroll. */
export async function violations(page:Page){return (await new AxeBuilder({page}).disableRules(['skip-link']).analyze()).violations;}
/** Sets what a household eats in a normal week, as administration does. */
export async function setAmounts(page:Page,amounts:Record<string,number|string>){
  const me=await (await page.request.get('/api/v1/me')).json();const path=`/api/v1/admin/households/${me.households[0].id}/week-needs`;
  const {revision,members:_members,swipes:_swipes,...needs}=await (await page.request.get(path)).json();
  const saved=await page.request.put(path,{headers:{origin:new URL(page.url()).origin},data:{...needs,...amounts,expected_revision:revision}});
  expect(saved.status()).toBe(200);
}
export const fits=(page:Page)=>page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth);

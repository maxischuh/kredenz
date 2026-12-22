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

import { test, expect } from '@playwright/test';
import { openAs } from './session';

test('German first visit, anonymous persistence, immediate errors, account isolation and offline retry', async ({ browser }, testInfo) => {
  const context = await browser.newContext({locale:'en-GB', viewport:{width:320,height:568}, baseURL:'http://127.0.0.1:4174'});
  const second = await browser.newContext({locale:'en-GB', baseURL:'http://127.0.0.1:4174'});
  try {
    const page = await context.newPage();
    await page.goto('/#account');
    await expect(page.getByLabel('Sprache',{exact:true})).toHaveValue('de');
    await page.getByLabel('Sprache',{exact:true}).selectOption('en');
    await expect(page.getByRole('heading',{name:'Who are you?',exact:true})).toBeVisible();
    await page.reload();
    await expect(page.getByLabel('Language',{exact:true})).toHaveValue('en');
    await openAs(page,'language-owner','#account');
    await expect(page.getByRole('button',{name:'Benutzer wechseln',exact:true})).toBeVisible();
    await page.screenshot({path:testInfo.outputPath('language-de.png'),fullPage:true});
    await page.getByLabel('Sprache',{exact:true}).selectOption('en');
    await expect(page.getByRole('button',{name:'Switch user',exact:true})).toBeVisible();
    await expect(page.getByText('Saving language …',{exact:true})).toHaveCount(0);
    const otherDevice = await second.newPage();
    await openAs(otherDevice,'language-owner','#account');
    await expect(otherDevice.getByRole('button',{name:'Switch user',exact:true})).toBeVisible();
    // Raw server prose must never become UI copy; selection rolls back with a translated retry.
    await page.route('**/api/v1/me', route => route.request().method() === 'PATCH' ? route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:{code:'DATABASE_UNAVAILABLE',message:'DO NOT DISPLAY SERVER PROSE'}})}) : route.continue());
    await page.getByLabel('Language',{exact:true}).selectOption('de');
    await expect(page.getByLabel('Language',{exact:true})).toHaveValue('en');
    await expect(page.getByText('The language could not be saved.',{exact:true})).toBeVisible();
    await expect(page.getByText('DO NOT DISPLAY SERVER PROSE')).toHaveCount(0);
    await page.unroute('**/api/v1/me');
    await page.getByRole('button',{name:'Retry',exact:true}).click();
    await expect(page.getByRole('button',{name:'Benutzer wechseln',exact:true})).toBeVisible();
    await expect(page.getByText('Sprache wird gespeichert …',{exact:true})).toHaveCount(0);
    await otherDevice.evaluate(() => window.dispatchEvent(new Event('focus')));
    await expect(otherDevice.getByRole('button',{name:'Benutzer wechseln',exact:true})).toBeVisible();
    await context.setOffline(true);
    await page.getByLabel('Sprache',{exact:true}).selectOption('en');
    await expect(page.getByText('Language selection has not been saved.',{exact:true})).toBeVisible();
    await context.setOffline(false);
    await page.getByRole('button',{name:'Retry',exact:true}).click();
    await expect(page.getByText('Language selection has not been saved.',{exact:true})).toHaveCount(0);
    expect(await page.evaluate(() => document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
    await expect(page.locator('html')).toHaveAttribute('lang','en');
    await expect(page.getByRole('option',{name:'Browserhaushalt Y',exact:true})).toHaveCount(1);
    await page.screenshot({path:testInfo.outputPath('language-en.png'),fullPage:true});
    await page.getByRole('button',{name:'Switch user',exact:true}).click();
    await expect(page.getByLabel('Language',{exact:true})).toHaveValue('en');
    await page.getByRole('button',{name:'language-other',exact:true}).click();
    await expect(page.getByRole('heading',{name:'Bibliothek',exact:true})).toBeVisible();
    await expect(page.locator('html')).toHaveAttribute('lang','de');
  } finally { await context.close(); await second.close(); }
});

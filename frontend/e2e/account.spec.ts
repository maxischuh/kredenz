import {test,expect} from '@playwright/test';
import {openAs,violations} from './session';

test('personal links, the user picker, household choice and switching users',async({browser,page},info)=>{
  await page.setViewportSize({width:320,height:568});
  await page.goto('/#week');
  await expect(page.getByRole('heading',{name:'Wer bist du?',exact:true})).toBeVisible();
  expect(await violations(page)).toEqual([]);
  expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:info.outputPath('picker-de.png'),fullPage:true});
  // Choosing a name forwards to the requested view and turns the address into a personal link.
  await page.getByRole('button',{name:'browser-owner',exact:true}).click();
  await expect(page.getByRole('link',{name:'Woche',exact:true})).toHaveAttribute('aria-current','page');
  await expect(page).toHaveURL(/\/\?user=browser-owner#week/);
  // Neither language nor household takes room in the header.
  await expect(page.locator('.app-header').getByRole('combobox')).toHaveCount(0);
  // The browser remembers the user without a link.
  await page.goto('/');
  await expect(page).toHaveURL(/\?user=browser-owner/);
  await page.getByRole('link',{name:'browser-owner · Einstellungen',exact:true}).click();
  const household=page.getByLabel('Haushalt',{exact:true});
  await household.selectOption({label:'Browserhaushalt Y'});
  await expect(page.getByText('browser-other, browser-owner, language-other, language-owner',{exact:true})).toBeVisible();
  await page.reload();
  await expect(household.locator('option:checked')).toHaveText('Browserhaushalt Y');
  expect(await violations(page)).toEqual([]);
  expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:info.outputPath('settings-de.png'),fullPage:true});
  // Another person's link wins over the remembered user; names ignore case.
  await openAs(page,'Browser-Other','#account');
  await expect(page.locator('.settings-row strong')).toHaveText('browser-other');
  await expect(page).toHaveURL(/\?user=browser-other#account/);
  const cookies=await page.context().cookies();
  await page.getByRole('button',{name:'Benutzer wechseln',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Wer bist du?',exact:true})).toBeVisible();
  await expect(page).not.toHaveURL(/user=/);
  await page.reload();
  await page.getByRole('button',{name:'browser-member',exact:true}).click();
  await expect(page.getByText('Du gehörst derzeit keinem Haushalt an.')).toBeVisible();
  // An unknown name asks instead of failing silently.
  await page.goto('/?user=nobody');
  await expect(page.getByRole('alert')).toHaveText('Dieser Benutzer wurde nicht gefunden.');
  await expect(page.getByRole('button',{name:'browser-owner',exact:true})).toBeVisible();
  const replay=await browser.newContext({baseURL:'http://127.0.0.1:4174'});
  try{await replay.addCookies(cookies);expect((await replay.request.get('/api/v1/me')).status()).toBe(401);}finally{await replay.close();}
});

for(const language of ['de','en'] as const){
 test(`administration creates a household and its users in ${language}`,async({page},info)=>{
  const say=(de:string,en:string)=>language==='en'?en:de;const user='neu-'+language,house='Neuer Haushalt '+language;
  await page.setViewportSize({width:320,height:568});await page.goto('/');
  await page.getByLabel('Sprache',{exact:true}).selectOption(language);
  await page.getByRole('link',{name:say('Verwaltung','Administration'),exact:true}).click();
  await page.getByLabel(say('Name des Haushalts','Household name'),{exact:true}).fill(house);
  await page.getByLabel(say('Zeitzone','Time zone'),{exact:true}).fill('Not/AZone');
  await page.getByRole('button',{name:say('Haushalt anlegen','Create household'),exact:true}).click();
  await expect(page.getByRole('alert')).toHaveText(say('Gib eine gültige IANA-Zeitzone ein.','Enter a valid IANA time zone.'));
  await page.getByLabel(say('Zeitzone','Time zone'),{exact:true}).fill('Europe/Berlin');
  await page.getByRole('button',{name:say('Haushalt anlegen','Create household'),exact:true}).click();
  const card=page.getByRole('article',{name:house,exact:true});await expect(card).toBeVisible();
  await page.getByLabel(say('Benutzername','Username'),{exact:true}).fill(user);
  await page.getByLabel(say('Haushalt des Benutzers','Household of the user'),{exact:true}).selectOption({label:house});
  await page.getByRole('button',{name:say('Benutzer anlegen','Create user'),exact:true}).click();
  await expect(card).toContainText(user);
  await card.getByLabel(say('Mitglied hinzufügen','Add member'),{exact:true}).selectOption('browser-member');
  const remove=card.getByRole('button',{name:say(`browser-member aus ${house} entfernen`,`Remove browser-member from ${house}`),exact:true});
  await expect(remove).toBeVisible();await remove.click();await expect(remove).toHaveCount(0);
  await page.getByLabel(say('Benutzername','Username'),{exact:true}).fill(user.toUpperCase());
  await page.getByRole('button',{name:say('Benutzer anlegen','Create user'),exact:true}).click();
  await expect(page.getByRole('alert')).toHaveText(say('Dieser Benutzername ist bereits vergeben.','This username already exists.'));
  await expect(page.getByRole('alert')).toBeInViewport();
  expect(await violations(page)).toEqual([]);
  expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:info.outputPath(`admin-${language}.png`),fullPage:true});
  await page.emulateMedia({colorScheme:'dark'});expect(await violations(page)).toEqual([]);
  // The listed personal link opens the new user's own view.
  await page.getByRole('link',{name:new RegExp(`\\?user=${user}$`)}).click();
  await expect(page.getByRole('heading',{name:'Bibliothek',exact:true})).toBeVisible();
  await page.locator('.profile-link').click();
  await expect(page.locator('#active-household option:checked')).toHaveText(house);
 });
}

test('administration sets the default language for people who have not chosen one',async({page})=>{
  let language='en';const saved:unknown[]=[];
  await page.route('**/api/v1/settings',route=>route.fulfill({json:{default_language:language}}));
  await page.route('**/api/v1/admin/settings',route=>{saved.push(route.request().postDataJSON());language=route.request().postDataJSON().default_language;return route.fulfill({json:{default_language:language}});});
  await page.goto('/#admin');
  const setting=page.getByLabel('Default language',{exact:true});
  await expect(setting).toHaveValue('en');
  await setting.selectOption('de');
  await expect(page.getByLabel('Standardsprache',{exact:true})).toHaveValue('de');
  await expect(page.locator('html')).toHaveAttribute('lang','de');
  expect(saved).toEqual([{default_language:'de'}]);
  expect(await violations(page)).toEqual([]);
  // A choice made in this browser wins over the default.
  await page.goto('/#account');await page.getByLabel('Sprache',{exact:true}).selectOption('en');
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('lang','en');
});

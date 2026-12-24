import {test,expect} from '@playwright/test';
import {fits,openAs,setAmounts,setLanguage,violations} from './session';

for(const language of ['de','en'] as const){
 const en=language==='en';const text=(de:string,english:string)=>en?english:de;

 test(`recipes are found by word, ingredient, cuisine and time in ${language}`,async({page},info)=>{
  await page.setViewportSize({width:320,height:568});await openAs(page,'search-'+language);await setLanguage(page,language);
  const cards=page.locator('.recipe-card'),count=page.locator('.recipe-count');const field=page.getByRole('searchbox',{name:text('Rezepte suchen','Search recipes'),exact:true});
  await expect(count).toHaveText(text('42 Rezepte','42 recipes'));await expect(page.locator('.recipe-card.lead')).toHaveCount(1);
  // The search never moves while results change.
  const place=async()=>(await field.boundingBox())!.y;const before=await place();
  await field.fill(text('kichererbsen','chickpea'));
  await expect(cards.first()).toContainText(text('Geröstete Kichererbsen','Chickpea curry'));await expect(page.locator('.recipe-card.lead')).toHaveCount(0);
  // Hummus only contains them, so it comes after every dish named after them.
  const titles=await page.locator('.recipe-card .recipe-title').allTextContents();
  expect(titles.findIndex(title=>title.startsWith('Hummus'))).toBeGreaterThan(titles.findIndex(title=>/Curry|curry/.test(title)));expect(await place()).toBe(before);
  await field.fill(text('kaesespaetzle','spaetzle'));await expect(cards).toHaveCount(1);
  await field.fill('xyz');await expect(page.getByText(text('Dazu passt kein Rezept. Versuche weniger Wörter oder einen anderen Filter.','No recipe matches this. Try fewer words or another filter.'),{exact:true})).toBeVisible();
  await page.getByRole('button',{name:text('Suche zurücksetzen','Clear search'),exact:true}).click();await expect(field).toHaveValue('');await expect(count).toHaveText(text('42 Rezepte','42 recipes'));
  await page.getByLabel(text('Nach Küche filtern','Filter by cuisine'),{exact:true}).selectOption('asian');await expect(cards).toHaveCount(2);
  await page.getByLabel(text('Nach Gesamtzeit filtern','Filter by total time'),{exact:true}).selectOption('20');await expect(count).toHaveText(/^[01] /);
  await page.getByLabel(text('Nach Gesamtzeit filtern','Filter by total time'),{exact:true}).selectOption('');await expect(cards).toHaveCount(2);
  expect(await fits(page)).toBe(true);expect(await violations(page)).toEqual([]);await page.screenshot({path:info.outputPath('library.png')});
  // The search is still there after looking at a recipe.
  await cards.first().getByRole('button').click();await expect(page.locator('.recipe-detail h2')).toBeVisible();
  // A person decides about the cuisine.
  await page.locator('.type-editor > summary').click();await page.locator('.type-editor').getByRole('combobox',{name:text('Küche','Cuisine')}).selectOption('indian');
  await page.getByRole('button',{name:text('Art speichern','Save type'),exact:true}).click();await expect(page.locator('.type-editor > summary')).toContainText(text('Indisch','Indian'));
  await page.getByRole('button',{name:text('Zur Bibliothek','Back to library'),exact:true}).click();await expect(page.getByLabel(text('Nach Küche filtern','Filter by cuisine'),{exact:true})).toHaveValue('asian');
  await page.getByRole('button',{name:text('Rezepte sortieren','Sort recipes'),exact:true}).click();
  await page.getByLabel(/^(Küche von|Cuisine of) /).first().selectOption('none');expect(await fits(page)).toBe(true);expect(await violations(page)).toEqual([]);
  await page.getByRole('button',{name:text('Fertig','Done'),exact:true}).click();await expect(cards).toHaveCount(1);
 });

 test(`a wish reaches the vote, the others and the week in ${language}`,async({page,browser},info)=>{
  await page.setViewportSize({width:320,height:568});await openAs(page,'search-'+language,'#discover');await setLanguage(page,language);
  await setAmounts(page,{mains:1,breakfasts:0,snacks:0,desserts:0});await page.reload();
  const next=(target=page,name=text('^Nächste Woche','^Next week'))=>target.getByRole('button',{name:new RegExp(name)}).first().click();await next();
  const find=text('Wunschgericht suchen','Find a dish you want');await page.getByRole('button',{name:find,exact:true}).click();
  const sheet=page.getByRole('dialog',{name:find,exact:true});await sheet.getByRole('searchbox').fill('dal');
  await expect(sheet.locator('.wish-rows li')).toHaveCount(1);const height=(await sheet.boundingBox())!.height;
  // What is in it, without leaving the search.
  await sheet.locator('.wish-dish').click();await expect(sheet.locator('.pinned-details')).toContainText(text('Rote Linsen','Red lentils'));
  expect(await violations(page)).toEqual([]);await page.screenshot({path:info.outputPath('wish.png')});
  await sheet.locator('.wish-dish').click();
  await sheet.getByRole('button',{name:text('Linsen-Dal wünschen','Add Lentil dal to the vote'),exact:true}).click();
  await expect(sheet.getByRole('button',{name:text('Linsen-Dal ist einer deiner Favoriten','Lentil dal is one of your favourites'),exact:true})).toBeDisabled();
  expect((await sheet.boundingBox())!.height).toBeCloseTo(height,1);
  await page.keyboard.press('Escape');await expect(sheet).toHaveCount(0);
  // The vote has started behind the sheet, with the wish as the own choice.
  await expect(page.locator('.discovery-card')).toBeVisible();expect(await fits(page)).toBe(true);await page.screenshot({path:info.outputPath('deck.png')});
  for(const viewport of [{width:320,height:568},{width:390,height:844}]){await page.setViewportSize(viewport);await expect(page.locator('.vote-actions')).toBeInViewport({ratio:1});}
  // The heading, the number of cards and all buttons fit beside each other.
  await page.setViewportSize({width:320,height:568});expect(await page.locator('.deck-heading').evaluate(node=>{const title=node.querySelector('.deck-title')!;return title.scrollWidth<=title.clientWidth&&title.getBoundingClientRect().right<=node.querySelector('button')!.getBoundingClientRect().left;})).toBe(true);
  // A second wish, this time from the recipe itself.
  const peer=await browser.newContext({viewport:{width:1280,height:800}});
  try{
   const other=await peer.newPage();await openAs(other,'search-peer-'+language);await setLanguage(other,language);
   await other.getByRole('searchbox').fill('brownies');await other.getByRole('button',{name:/^Brownies/}).click();
   await other.getByRole('button',{name:text('Dieses Gericht wünschen','Wish for this dish'),exact:true}).click();
   const when=other.getByRole('dialog');await when.getByRole('button',{name:new RegExp(text('^Nächste Woche','^Next week'))}).click();
   await expect(other.locator('.recipe-wish')).toContainText(text('gewünscht','Added to the vote'));await other.screenshot({path:info.outputPath('recipe-desktop.png')});
   await other.getByRole('link',{name:text('Zu Entdecken','Go to Discover'),exact:true}).click();
   // The first card is the other person's wish, and it does not say so.
   await expect(other.locator('.dish-title')).toHaveText(text('Linsen-Dal','Lentil dal'));
   await other.getByRole('button',{name:text('Wunschgericht suchen','Find a dish you want'),exact:true}).click();
   await other.getByRole('dialog').getByLabel(text('Nach Küche filtern','Filter by cuisine'),{exact:true}).selectOption('italian');await expect(other.locator('.wish-rows li')).toHaveCount(8);
   expect(await violations(other)).toEqual([]);await other.screenshot({path:info.outputPath('wish-desktop.png')});await other.keyboard.press('Escape');
   await other.getByRole('button',{name:text('Ja','Yes'),exact:true}).click();
   await expect(other.getByRole('region',{name:text('Hauptgerichte','Main dishes'),exact:true})).toContainText(text('Linsen-Dal','Lentil dal'));
  }finally{await peer.close();}
  // One main was needed, but the dessert wish is still asked.
  await page.reload();await next();await expect(page.locator('.dish-title')).toHaveText('Brownies');await page.getByRole('button',{name:text('Ja','Yes'),exact:true}).click();
  await page.getByRole('button',{name:text('Woche füllen','Fill the week'),exact:true}).click();
  await expect(page.locator('.weekly-plan')).toContainText(text('Linsen-Dal','Lentil dal'));await expect(page.locator('.weekly-plan')).toContainText('Brownies');
 });
}

import {test,expect} from '@playwright/test';
import {openAs,setLanguage,violations} from './session';

type Kind='main'|'breakfast'|'snack'|'dessert'|'sauce';
const recipe=(kind:Kind,index:number)=>({
  id:`book:${kind}:${index}`,title:`Test ${kind} ${String(index).padStart(2,'0')}`,dish_types:[kind],treat:kind==='dessert',good_leftover:null,
  servings:{amount:kind==='main'?2:4,basis:index===0?'estimated':'stated'},
  ingredients:[{line:'100 g Testreis',name:'Testreis',amount:100,unit:'g',section:'dry_goods',certain:true}],
  parts:kind==='main'?['testreis kochen']:[],questions:index===0?['Synthetic open question?']:[],
  new:{source:'Synthetic cookbook',instructions:['Synthetic step.']},
});

for(const language of ['de','en'] as const){
 test(`prepared recipes become a small vote, a filled week and a shopping list in ${language}`,async({page},testInfo)=>{
  const en=language==='en';const text=(de:string,english:string)=>en?english:de;
  const errors:string[]=[];page.on('pageerror',error=>errors.push(error.message));
  await page.setViewportSize({width:390,height:844});
  await openAs(page,'flow-'+language);
  if(en)await setLanguage(page,'en');

  // Import the file an agent prepared.
  const recipes=[...Array.from({length:18},(_,index)=>recipe('main',index)),...(['breakfast','snack','dessert','sauce'] as const).flatMap(kind=>[0,1,2,3,4].map(index=>recipe(kind,index)))];
  await page.locator('.import-panel > summary').click();
  await page.locator('input[type=file]').setInputFiles({name:'kredenz-recipes.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({format:'kredenz-recipes',version:1,recipes}))});
  await page.getByRole('button',{name:text('Import starten','Start import'),exact:true}).click();
  await expect(page.getByTestId('import-created')).toHaveText('38');
  // The heading counts the whole library, not just the first page of cards.
  await expect(page.locator('.recipe-count')).toHaveText(text('38 Rezepte','38 recipes'));

  // Filter and correct a type.
  await page.getByLabel(text('Nach Art filtern','Filter by type')).selectOption('sauce');
  await expect(page.locator('.recipe-card')).toHaveCount(5);
  await expect(page.locator('.recipe-count')).toHaveText(text('5 Rezepte','5 recipes'));
  await page.getByRole('button',{name:text('Rezepte sortieren','Sort recipes'),exact:true}).click();
  await page.getByRole('searchbox').fill('sauce 04');
  const correction=page.getByLabel(text('Art von Test sauce 04','Type of Test sauce 04'),{exact:true});
  await correction.selectOption('side');await expect(page.locator('.type-rows li')).toHaveAttribute('data-origin','user');
  expect(await violations(page)).toEqual([]);
  await page.screenshot({path:testInfo.outputPath(`sorting-${language}.png`)});
  await page.getByRole('button',{name:text('Fertig','Done'),exact:true}).click();
  await expect(page.locator('.recipe-card')).toHaveCount(4);
  await page.getByRole('button',{name:/Test sauce 00/}).click();
  await expect(page.getByText('Synthetic open question?')).toBeVisible();
  await expect(page.getByText(text('Die Portionszahl ist geschätzt.','The serving count is an estimate.'))).toBeVisible();

  // The suggested deck covers the week and stays small.
  await page.locator('.main-navigation a').first().click();
  await page.getByRole('button',{name:text('Neue Runde starten','Start a new round'),exact:true}).click();
  await page.getByLabel(text('Wochenbeginn (Montag)','Week beginning (Monday)'),{exact:true}).fill('2027-01-04');
  await expect(page.getByText(text('22 Rezepte zur Abstimmung','22 recipes to vote on'),{exact:true})).toBeVisible();
  await expect(page.locator('.deck-suggestion')).not.toContainText('sauce');
  await page.locator('.week-needs > summary').click();
  await page.getByLabel(text('Hauptgerichte kochen','Main dishes to cook'),{exact:true}).selectOption('4');
  await page.getByRole('button',{name:text('Woche speichern','Save week'),exact:true}).click();
  await expect(page.getByText(text('16 Rezepte zur Abstimmung','16 recipes to vote on'),{exact:true})).toBeVisible();
  await page.locator('.deck-suggestion input[type=checkbox]').first().uncheck();
  await expect(page.getByText(text('15 Rezepte zur Abstimmung','15 recipes to vote on'),{exact:true})).toBeVisible();
  expect(await violations(page)).toEqual([]);
  expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:testInfo.outputPath(`deck-${language}.png`)});
  await page.getByRole('button',{name:text('Neue Runde starten','Start a new round'),exact:true}).click();
  for(let card=1;card<=15;card++){
   await expect(page.locator('.deck-heading')).toContainText(`${card} / 15`);
   await page.locator('.vote-actions [data-choice=yes]').click();
  }

  // One tap fills the week. Four mains at seven dinners means dishes are cooked for two evenings.
  await page.getByRole('button',{name:text('Woche füllen','Fill the week'),exact:true}).click();
  await expect(page.locator('.weekly-plan')).toBeVisible();
  await expect(page.locator('.week-gaps')).toHaveCount(0);
  await expect(page.locator('.week-total')).toContainText('21');
  await expect(page.locator('.day').nth(1)).toHaveText(/(Mittagessen|Lunch)[\s\S]*(Abendessen|Dinner)/);
  await expect(page.getByText(text('1 Arbeitsschritt nur einmal erledigen','Do 1 step only once'),{exact:true})).toBeVisible();
  expect(await violations(page)).toEqual([]);
  await page.screenshot({path:testInfo.outputPath(`week-${language}.png`),fullPage:true});
  await page.getByRole('button',{name:text('Wochenplan bestätigen','Confirm weekly plan'),exact:true}).click();
  await expect(page.getByRole('button',{name:text('Wochenplan bestätigen','Confirm weekly plan'),exact:true})).toHaveCount(0);
  await page.locator('.main-navigation a').nth(2).click();
  await page.getByRole('button',{name:text('Einkauf neu berechnen','Recalculate shopping'),exact:true}).click();
  await expect(page.locator('.shopping-item')).toHaveCount(1);
  await expect(page.locator('.shopping-item')).toContainText('Testreis');
  expect(errors).toEqual([]);
 });
}

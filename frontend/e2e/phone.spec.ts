import {test,expect} from '@playwright/test';
import {openAs,setLanguage,violations} from './session';

test('the home screen app has its name, icons and no fixed start address',async({page})=>{
  await openAs(page,'avatar-de');
  const manifest=await (await page.request.get('/manifest.json')).json();
  expect(manifest).toMatchObject({name:'Kredenz',display:'standalone'});
  // Without start_url the icon opens the personal link it was added from.
  expect(manifest.start_url).toBeUndefined();
  const touch=await page.locator('link[rel=apple-touch-icon]').evaluateAll(links=>links.map(link=>({src:link.getAttribute('href')!,sizes:link.getAttribute('sizes')!})));
  expect(touch).toHaveLength(2);
  for(const icon of [...manifest.icons,...touch]){
    const size=await page.evaluate(async src=>{const image=new Image();image.src=src;await image.decode();return `${image.naturalWidth}x${image.naturalHeight}`;},icon.src);
    expect(size).toBe(icon.sizes);
  }
});
test('the navigation stays still while tabs change and lists keep their place',async({page})=>{
  await page.setViewportSize({width:390,height:500});await openAs(page,'avatar-de');
  await expect(page.locator('.recipe-card')).toBeVisible();
  const scroller=page.locator('.app-scroll');const top=()=>scroller.evaluate(element=>element.scrollTop);
  await scroller.evaluate(element=>{element.scrollTop=120;});await expect.poll(top).toBe(120);
  expect(await page.evaluate(()=>[scrollY,document.documentElement.scrollHeight-innerHeight])).toEqual([0,0]);
  await page.evaluate(()=>{const seen=new Set<string>();(window as unknown as {seen:Set<string>}).seen=seen;const watch=()=>{
    const boxes=[...document.querySelectorAll('.main-navigation,.main-navigation *')].map(element=>{const box=element.getBoundingClientRect();return [box.x,box.y,box.width,box.height].join();});
    seen.add(boxes.join('|'));requestAnimationFrame(watch);};watch();});
  for(const name of ['Entdecken','Woche','Einkauf','Bibliothek']){
    const link=page.getByRole('link',{name,exact:true});const box=(await link.boundingBox())!;
    await page.mouse.move(box.x+box.width/2,box.y+box.height/2);await page.mouse.down();await page.waitForTimeout(120);await page.mouse.up();
    await expect(link).toHaveAttribute('aria-current','page');await page.waitForTimeout(250);
  }
  expect(await page.evaluate(()=>(window as unknown as {seen:Set<string>}).seen.size)).toBe(1);
  await expect.poll(top).toBe(120);
  await page.getByRole('link',{name:'Bibliothek',exact:true}).click();await expect.poll(top).toBe(0);
});
for(const language of ['de','en'] as const){
 test(`recipes highlight quantities, convert portions and tick off lines in ${language}`,async({page})=>{
  const say=(de:string,en:string)=>language==='en'?en:de;
  await page.setViewportSize({width:320,height:640});
  await openAs(page,language==='en'?'avatar-en-with-a-rather-long-username':'avatar-de');
  if(language==='en')await setLanguage(page,'en');
  await page.getByRole('button',{name:/Testgericht mit Linsen/}).click();
  const amounts=page.locator('.ingredient-list .amount');await expect(amounts).toHaveText(['200 g','600 ml']);
  const more=page.getByRole('button',{name:say('Mehr Portionen','More servings'),exact:true});
  await more.click();await more.click();
  await expect(amounts).toHaveText(['300 g','900 ml']);
  await expect(page.getByText(say('Mengen umgerechnet.','Quantities converted.'))).toBeVisible();
  const lentils=page.getByRole('checkbox',{name:'300 g rote Linsen',exact:true});
  await lentils.check();await expect(lentils).toBeChecked();
  await page.getByRole('checkbox',{name:'Linsen abspülen.',exact:true}).check();
  await page.waitForTimeout(400);
  for(const colorScheme of ['light','dark'] as const){await page.emulateMedia({colorScheme});expect(await violations(page)).toEqual([]);}
  expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
  await page.getByRole('button',{name:say('Zurücksetzen','Reset'),exact:true}).click();
  await expect(amounts).toHaveText(['200 g','600 ml']);await expect(page.getByRole('checkbox',{name:'200 g rote Linsen',exact:true})).toBeChecked();
 });
}
test('dropdowns and date fields look the same in every view and stay on the page',async({page})=>{
  await page.setViewportSize({width:320,height:640});await openAs(page,'avatar-de','#account');
  const looks=new Set<string>();const seen:string[]=[];
  const collect=async(name:string)=>{
    const fields=await page.locator('select,input[type=date],input[type=datetime-local]').evaluateAll(elements=>elements.filter(element=>element.checkVisibility()).map(element=>{
      const {appearance,backgroundColor,backgroundImage,borderColor,borderRadius,borderWidth,color,fontSize,fontWeight,height,paddingLeft,textAlign}=getComputedStyle(element);
      const box=element.getBoundingClientRect();
      return {look:JSON.stringify({appearance,backgroundColor,backgroundImage,borderColor,borderRadius,borderWidth,color,fontSize,fontWeight,height,paddingLeft,textAlign}),inside:box.left>=15&&box.right<=innerWidth-15};}));
    expect(fields.length,name).toBeGreaterThan(0);expect(fields.every(field=>field.inside),name).toBe(true);
    fields.forEach(field=>looks.add(field.look));seen.push(name);
    await page.screenshot({path:test.info().outputPath(`${name}.png`)});
  };
  await expect(page.locator('#active-household')).toBeVisible();await collect('settings');
  await page.goto('/#library');await expect(page.locator('.library-tools select')).toBeVisible();await collect('library');
  await page.getByRole('button',{name:'Rezepte sortieren',exact:true}).click();await expect(page.locator('.type-rows select').first()).toBeVisible();await collect('sorting');
  await page.goto('/#week');await page.getByRole('button',{name:'Neue Woche planen',exact:true}).click();await collect('week');
  // iOS ignores the width of date fields that keep their native appearance.
  await expect(page.locator('#plan-week')).toHaveCSS('appearance','none');
  await page.goto('/#discover');await page.getByRole('button',{name:'Neue Runde starten',exact:true}).click();
  await page.locator('.week-needs>summary').click();await expect(page.locator('.week-needs select').first()).toBeVisible();await collect('discover');
  expect([...looks]).toHaveLength(1);expect(seen).toHaveLength(5);
});

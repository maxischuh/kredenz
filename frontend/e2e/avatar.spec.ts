import {test,expect,type Page} from '@playwright/test';
import {openAs,setLanguage,violations} from './session';

/** A synthetic photo with more pixels and bytes than the server accepts, so it must be scaled down first. */
async function largePhoto(page:Page){
  const base64=await page.evaluate(async()=>{
    const canvas=document.createElement('canvas');canvas.width=6000;canvas.height=4000;const context=canvas.getContext('2d')!;
    const tile=document.createElement('canvas');tile.width=tile.height=500;const small=tile.getContext('2d')!;const noise=small.createImageData(500,500);
    for(let index=0;index<noise.data.length;index++)noise.data[index]=index%4===3?255:Math.random()*256;
    small.putImageData(noise,0,0);context.fillStyle=context.createPattern(tile,'repeat')!;context.fillRect(0,0,6000,4000);
    context.fillStyle='#2f7fd0';context.fillRect(1000,0,4000,4000);context.fillStyle='#ffd27a';context.beginPath();context.arc(3000,2000,1200,0,7);context.fill();
    const url=canvas.toDataURL('image/jpeg',.95);return url.slice(url.indexOf(',')+1);
  });
  return Buffer.from(base64,'base64');
}
for(const language of ['de','en'] as const){
 test(`the header shows the user with a chosen color or picture in ${language}`,async({browser,page},info)=>{
  const say=(de:string,en:string)=>language==='en'?en:de;const user=language==='en'?'avatar-en-with-a-rather-long-username':'avatar-de';
  const check=async()=>{expect(await violations(page)).toEqual([]);expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);};
  await page.setViewportSize({width:320,height:640});await openAs(page,user);
  if(language==='en')await setLanguage(page,'en');
  const link=page.getByRole('link',{name:user+say(' · Einstellungen',' · Settings'),exact:true});
  // Only the avatar shows; the name stays available to screen readers and as a tooltip.
  await expect(link.locator('.avatar')).toHaveText('A');expect((await link.boundingBox())!.width).toBe(44);await expect(link).toHaveAttribute('title',new RegExp('^'+user));
  const [box,brand]=[(await link.boundingBox())!,(await page.locator('.brand').boundingBox())!];
  expect(box.x+box.width).toBeGreaterThan(290);expect(box.y).toBeLessThan(brand.y+brand.height);
  await check();await page.screenshot({path:info.outputPath(`header-${language}.png`)});
  // Corners come from one small scale and nothing casts a shadow, so shapes stay consistent.
  const shaped=()=>page.evaluate(()=>{
    const scale=['0px','2px','3px','10px','16px','24px','50%','16px 16px 0px 0px'];
    return [...document.querySelectorAll('body *')].filter(element=>{const style=getComputedStyle(element);
      return !scale.includes(style.borderRadius)||style.boxShadow!=='none';}).map(element=>element.outerHTML.slice(0,80));
  });
  expect(await shaped()).toEqual([]);
  await link.click();
  const colors=page.getByRole('group',{name:say('Farbe: ','Colour: ')});
  await expect(colors.getByRole('radio')).toHaveCount(8);
  expect(await shaped()).toEqual([]);
  await colors.getByRole('radio',{name:say('Blau','Blue'),exact:true}).check();
  await expect(link.locator('.avatar')).toHaveAttribute('data-color','blue');
  await expect(colors.getByRole('radio',{name:say('Blau','Blue'),exact:true})).toBeChecked();
  // The keyboard moves through the colors like any radio group.
  await page.keyboard.press('ArrowRight');await expect(link.locator('.avatar')).toHaveAttribute('data-color','purple');
  await check();await page.screenshot({path:info.outputPath(`colors-${language}.png`),fullPage:true});
  await page.emulateMedia({colorScheme:'dark'});await check();await page.screenshot({path:info.outputPath(`colors-dark-${language}.png`),fullPage:true});
  await page.emulateMedia({colorScheme:'light'});
  const input=page.locator('.avatar-settings input[type=file]');
  await input.setInputFiles({name:'broken.jpg',mimeType:'image/jpeg',buffer:Buffer.from('not a picture')});
  await expect(page.getByRole('alert')).toContainText(say('Dieses Bild kann nicht gelesen werden.','This picture cannot be read.'));
  const photo=await largePhoto(page);expect(photo.length).toBeGreaterThan(1024*1024);
  await input.setInputFiles({name:'photo.jpg',mimeType:'image/jpeg',buffer:photo});
  const image=link.locator('img');await expect(image).toBeVisible();await expect(page.getByRole('alert')).toHaveCount(0);
  await expect.poll(()=>image.evaluate((element:HTMLImageElement)=>element.naturalWidth)).toBe(256);
  // The color stays, because it marks this person's purchases.
  await expect(colors.getByRole('radio')).toHaveCount(8);await check();await page.screenshot({path:info.outputPath(`picture-${language}.png`),fullPage:true});
  const other=await browser.newContext({baseURL:'http://127.0.0.1:4174',viewport:{width:390,height:844}});
  try{
    const phone=await other.newPage();await openAs(phone,user,'#discover');await expect(phone.locator('.profile-link img')).toBeVisible();
    await phone.waitForLoadState('networkidle');await phone.screenshot({path:info.outputPath(`discover-${language}.png`)});
  }finally{await other.close();}
  await page.getByRole('button',{name:say('Bild entfernen','Remove picture'),exact:true}).click();
  await expect(link.locator('.avatar')).toHaveText('A');await expect(link.locator('.avatar')).toHaveAttribute('data-color','purple');
  // A failed save returns to the saved color and explains why.
  await page.route('**/api/v1/me/avatar',route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:{code:'DATABASE_UNAVAILABLE'}})}));
  await colors.getByRole('radio',{name:say('Rot','Red'),exact:true}).click();
  await expect(page.getByRole('alert')).toHaveText(say('Die Datenbank ist derzeit nicht erreichbar.','The database is currently unavailable.'));
  await expect(colors.getByRole('radio',{name:say('Lila','Purple'),exact:true})).toBeChecked();
 });
}

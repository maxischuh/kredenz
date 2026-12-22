import {expect,test} from '@playwright/test';

test('brand fonts and colors come from Kredenz itself',async({page,baseURL})=>{
  const foreign:string[]=[];
  page.on('request',request=>{const url=request.url();if(/^https?:/.test(url)&&!url.startsWith(baseURL!))foreign.push(url);});
  await page.goto('/');
  await expect(page.getByRole('heading',{level:1})).toBeVisible();
  // The page title appears after the first request and is the first text in the headline font.
  await expect(page.getByRole('heading',{level:2})).toBeVisible();
  await page.evaluate(()=>document.fonts.ready);
  const loaded=await page.evaluate(()=>[...document.fonts].filter(font=>font.status==='loaded').map(font=>font.family.replaceAll('"','')));
  expect(new Set(loaded)).toEqual(new Set(['Federo','EB Garamond','Figtree']));
  expect(foreign).toEqual([]);
  const styles=()=>page.evaluate(()=>{const root=getComputedStyle(document.documentElement);return [root.backgroundColor,root.color,getComputedStyle(document.querySelector('h1')!).fontFamily.split(',')[0].replaceAll('"','')];});
  await page.emulateMedia({colorScheme:'light'});expect(await styles()).toEqual(['rgb(254, 242, 242)','rgb(124, 45, 18)','Federo']);
  await page.emulateMedia({colorScheme:'dark'});expect(await styles()).toEqual(['rgb(52, 19, 8)','rgb(254, 242, 242)','Federo']);
});

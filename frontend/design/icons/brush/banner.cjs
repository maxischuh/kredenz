// Renders the README header in the app's nameplate style, light and dark. Run from frontend/:
// node design/icons/brush/banner.cjs
const fs = require('fs');
const path = require('path');
const {chromium} = require('@playwright/test');

const frontend = path.join(__dirname, '../../..');
const font = (file, name, style = 'normal') => `@font-face{font-family:${name};font-style:${style};src:url(data:font/woff2;base64,${fs.readFileSync(path.join(frontend, 'node_modules', file)).toString('base64')})}`;
const component = fs.readFileSync(path.join(frontend, 'src/BrandMark.tsx'), 'utf8');
const viewBox = component.match(/viewBox="([^"]+)"/)[1];
const shapes = component.match(/<path d="[^"]+"\/>/g).join('');
const themes = {light: {page: '#fef2f2', text: '#7c2d12', quiet: '#86574a', line: '#e9cfc9'}, dark: {page: '#341308', text: '#fef2f2', quiet: '#dcb9ae', line: '#6b3a2a'}};

(async () => {
  const browser = await chromium.launch({channel: process.env.KREDENZ_TEST_BROWSER_CHANNEL});
  const page = await browser.newPage({viewport: {width: 880, height: 270}, deviceScaleFactor: 2});
  for (const [name, c] of Object.entries(themes)) {
    await page.setContent(`<style>
      ${font('@fontsource/federo/files/federo-latin-400-normal.woff2', 'Federo')}
      ${font('@fontsource-variable/eb-garamond/files/eb-garamond-latin-wght-italic.woff2', 'Garamond', 'italic')}
      body{margin:0;height:270px;background:${c.page};color:${c.text};display:flex;flex-direction:column;align-items:center;justify-content:center}
      .plate{display:flex;align-items:center;gap:26px}
      h1{margin:0;font:400 92px/1 Federo;letter-spacing:.05em}
      .rule{width:720px;border-top:1px solid ${c.line};margin:30px 0 22px}
      p{margin:0;font:italic 400 30px/1.2 Garamond;color:${c.quiet}}
    </style>
    <div class="plate"><svg height="118" viewBox="${viewBox}" fill="#f97316">${shapes}</svg><h1>KREDENZ</h1></div>
    <div class="rule"></div><p>Vote on dishes, plan the week, shop once.</p>`);
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({path: path.join(frontend, `../docs/assets/header-${name}.png`)});
  }
  await browser.close();
})();

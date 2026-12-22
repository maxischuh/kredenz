// Renders public/icon.svg to the PNG sizes the manifest and iOS ask for. Run from frontend/:
// python3 design/icons/brush/build.py && node design/icons/brush/render.cjs
const fs = require('fs');
const path = require('path');
const {chromium} = require('@playwright/test');

(async () => {
  const folder = path.join(__dirname, '../../../public');
  const source = 'data:image/svg+xml;base64,' + fs.readFileSync(path.join(folder, 'icon.svg')).toString('base64');
  const browser = await chromium.launch({channel: process.env.KREDENZ_TEST_BROWSER_CHANNEL});
  const page = await browser.newPage();
  for (const [name, size] of [['apple-touch-icon', 180], ['icon-192', 192], ['icon-512', 512], ['icon-1024', 1024]]) {
    await page.setViewportSize({width: size, height: size});
    await page.setContent(`<body style="margin:0"><img src="${source}" width="${size}" height="${size}" style="display:block">`);
    await page.locator('img').evaluate(image => image.decode());
    await page.screenshot({path: path.join(folder, `${name}.png`)});
  }
  await browser.close();
})();

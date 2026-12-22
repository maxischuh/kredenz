import { test, expect } from '@playwright/test';

for (const viewport of [{ width: 390, height: 844 }, { width: 320, height: 568 }]) {
  test(`shows real API status through proxy at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.goto('/');
    await page.locator('.system-information > summary').click();
    await expect(page.getByRole('heading', { name: 'Kredenz', exact: true })).toBeVisible();
    await expect(page.getByText('Erreichbar', { exact: true })).toBeVisible();
    await expect(page.getByText('Nicht erreichbar', { exact: true })).toBeVisible();
    const live = await page.request.get('/api/v1/health/live');
    expect(live.status()).toBe(200);
    expect(await live.json()).toEqual({ status: 'ok' });
    expect((await page.request.get('/api/v1/health/ready')).status()).toBe(503);
    expect(await page.evaluate(() => document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
  });
}

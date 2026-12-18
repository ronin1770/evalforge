import { test, expect } from '@playwright/test';
test('public placeholders and blocked workspace', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'EvalForge' })).toBeVisible();
  await page.getByRole('link', { name: 'Login placeholder' }).click();
  await expect(
    page.getByText('Not implemented.', { exact: false }),
  ).toBeVisible();
  await page.goto('/t/arbitrary/dashboard');
  await expect(
    page.getByText('Authenticated tenant navigation is disabled', {
      exact: false,
    }),
  ).toBeVisible();
});
test('narrow viewport has no navigation overflow', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await page.goto('/');
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
});

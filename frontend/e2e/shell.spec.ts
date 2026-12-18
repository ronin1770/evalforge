import { test, expect } from '@playwright/test';
test('public authentication pages and protected workspace', async ({
  page,
}) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'EvalForge' })).toBeVisible();
  await page.getByRole('link', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await expect(page.getByLabel('Email address')).toBeVisible();
  await page.getByRole('link', { name: 'Forgot password?' }).click();
  await expect(
    page.getByRole('heading', { name: 'Forgot password' }),
  ).toBeVisible();
  await page.goto('/t/arbitrary/dashboard');
  await expect(page).toHaveURL(/\/login$/);
});
test('narrow viewport has no navigation overflow', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await page.goto('/');
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
});

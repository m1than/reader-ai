// @trace FR-SESSION-4 INV-SESSION-1
// [browser] Red (V.web-session). The home: exactly one primary study control; the step moves after a rating; axe.
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

test('the home shows one primary study control', async ({ page }) => {
  await page.goto('/');
  const primary = page.getByRole('region', { name: /next step/i }).getByRole('button');
  await expect(primary).toHaveCount(1);
});

test.afterEach(async ({ request }) => {
  await request.post('/__test__/reset');
});

test('after a rating the step moves on', async ({ page, request }) => {
  await request.post('/__test__/recall-first');
  await page.goto('/');
  await page.getByRole('button', { name: 'Show answer' }).click();
  await page.getByRole('button', { name: 'Good' }).click();
  await expect(page.getByRole('region', { name: /next step/i })).not.toContainText('Good');
});

test('axe reports no serious or critical issue on the home', async ({ page }) => {
  await page.goto('/');
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')).toEqual([]);
});

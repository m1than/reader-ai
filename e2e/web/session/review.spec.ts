// @trace FR-SESSION-8
// [browser] Red (V.web-session). Start a review from the home, answer the first item by choosing an option, see Next; axe on /review/<route_id>.
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

const ROUTE = '0d'.repeat(32);

test('start a review from the home, answer the first item by choosing an option, see Next', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Start review' }).click();
  await page.getByRole('button', { name: 'Safety' }).click();
  await expect(page.getByRole('button', { name: 'Next' })).toBeVisible();
});

test('axe on /review/<route_id> reports no serious or critical issue', async ({ page }) => {
  await page.goto(`/review/${ROUTE}`);
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')).toEqual([]);
});

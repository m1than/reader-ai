// @trace FR-SESSION-9
// [browser] Red (V.web-session). Dispute a statement; it shows as disputed after a reload; axe on /progress.
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

test('dispute a statement; it shows as disputed after a reload', async ({ page }) => {
  await page.goto('/progress');
  await page.getByRole('button', { name: 'Dispute' }).first().click();
  await page.getByRole('button', { name: 'Send' }).click();
  await page.getByRole('button', { name: 'Not now' }).click().catch(() => undefined);
  await page.reload();
  await expect(page.getByText('Disputed')).toBeVisible();
});

test('axe on /progress reports no serious or critical issue', async ({ page }) => {
  await page.goto('/progress');
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')).toEqual([]);
});

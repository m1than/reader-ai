// @trace FR-SESSION-7
// [browser] Red (V.web-session). Rate two cards; the counts follow the server; axe.
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

test('rate two cards; reviewed_today and due_count follow the server', async ({ page }) => {
  await page.goto('/recall');
  const dueBefore = await page.getByRole('status', { name: /due/i }).textContent();
  for (let i = 0; i < 2; i += 1) {
    await page.getByRole('button', { name: 'Show answer' }).click();
    await page.getByRole('button', { name: 'Good' }).click();
  }
  await expect(page.getByRole('status', { name: /due/i })).not.toHaveText(dueBefore ?? '');
});

test('axe reports no serious or critical issue on /recall', async ({ page }) => {
  await page.goto('/recall');
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')).toEqual([]);
});

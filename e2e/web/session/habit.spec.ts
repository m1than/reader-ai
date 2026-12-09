// @trace FR-SESSION-12
// [browser] Red (V.web-session). Save a cue time; a later save without stack clears it; axe on /habit.
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

test('save a cue time; a later save without stack clears it', async ({ page }) => {
  await page.goto('/habit');
  await page.getByLabel(/Cue time/).fill('07:30');
  await page.getByLabel(/Place/).fill('Kitchen table');
  await page.getByLabel(/Stack/).fill('after coffee');
  await page.getByRole('button', { name: 'Save' }).click();
  await page.getByLabel(/Stack/).fill('');
  await page.getByRole('button', { name: 'Save' }).click();
  await page.reload();
  await expect(page.getByLabel(/Stack/)).toHaveValue('');
});

test('axe on /habit reports no serious or critical issue', async ({ page }) => {
  await page.goto('/habit');
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')).toEqual([]);
});

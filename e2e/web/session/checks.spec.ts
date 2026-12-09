// @trace FR-SESSION-18
// [browser] Red (V.web-session). A lesson session with a served dispute item shows it above the cells; answering it posts its serve_id; the bar count falls to 0.
import { expect, test } from '@playwright/test';

test('a lesson session with a served dispute item shows it above the cells, and answering posts its serve_id', async ({ page }) => {
  const posted: { serve_id?: string }[] = [];
  await page.route('**/api/learner/events', async (route) => {
    posted.push((route.request().postDataJSON() as { events: { serve_id?: string }[] }).events[0]!);
    await route.continue();
  });
  await page.goto('/lessons/a1000000-0000-4000-8000-000000000001');
  const block = page.getByRole('region', { name: 'Checks for today' });
  await expect(block).toBeVisible();
  await block.getByRole('button', { name: 'Skip' }).first().click();
  expect(posted.at(-1)?.serve_id).toMatch(/^5e/);
  await expect(page.getByRole('link', { name: /checks/i })).toContainText('0');
});

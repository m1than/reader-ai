// @trace FR-SESSION-10
// [browser] Red (V.web-session). Close after two answers shows the counted summary; a later post is refused and not retried.
import { expect, test } from '@playwright/test';

test('close after two answers shows the counted summary', async ({ page }) => {
  await page.goto('/lessons/a1000000-0000-4000-8000-000000000001');
  for (const option of ['Safety', 'Liveness']) await page.getByRole('button', { name: option }).first().click();
  await page.getByRole('button', { name: 'Close' }).click();
  await expect(page.getByRole('heading', { name: /summary/i })).toBeFocused();
  await expect(page.getByText(/2 answers/)).toBeVisible();
});

test('a later post is refused session_ended and is not retried', async ({ page }) => {
  let posts = 0;
  await page.route('**/api/learner/events', async (route) => {
    // The answers only: the diagram views post `diagram_shown` when they show, and those are refused too.
    if ((route.request().postDataJSON() as { events: { kind: string }[] }).events[0]?.kind === 'answer') posts += 1;
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ results: [{ id: 'x', status: 'refused', code: 'session_ended' }] }) });
  });
  await page.goto('/lessons/a1000000-0000-4000-8000-000000000001');
  await page.getByRole('button', { name: 'Safety' }).first().click();
  await expect(page.getByText(/session has ended/i)).toBeVisible();
  expect(posts).toBe(1);
});

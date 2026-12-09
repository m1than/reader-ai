// @trace FR-SESSION-5
// [browser] Red (V.web-session). The resume pointer: a lab run stores ids; the home's resume opens that cell in one click.
import { expect, test } from '@playwright/test';

// The test server's learner offers the fixture route by default (review.spec); the resume cases need none offered.
test.afterEach(async ({ request }) => {
  await request.post('/__test__/reset');
});

test('run a lab, reload, and the home resume opens that cell in one click', async ({ page, request }) => {
  await request.post('/__test__/no-route');
  await page.goto('/lessons/a1000000-0000-4000-8000-000000000002');
  await page.getByRole('button', { name: 'Run' }).first().click();
  await page.reload();
  await page.goto('/');
  await page.getByRole('link', { name: 'Resume' }).click();
  await expect(page).toHaveURL(/#cell-lab-a2$/);
});

test('a first-time learner resume opens the first lab in one click', async ({ page, request }) => {
  await request.post('/__test__/no-route');
  await page.goto('/');
  await page.getByRole('link', { name: 'Resume' }).click();
  await expect(page).toHaveURL(/#cell-lab-a1$/);
});

test('the stored value holds ids only', async ({ page }) => {
  await page.goto('/lessons/a1000000-0000-4000-8000-000000000002');
  await page.getByRole('button', { name: 'Run' }).first().click();
  const stored = await page.evaluate(() => Object.entries(localStorage).find(([k]) => k.startsWith('reader.session.resume.')));
  expect(stored?.[1]).not.toMatch(/print|source|answer/i);
  expect(JSON.parse(stored![1])).toEqual({ course_id: expect.any(String), lesson_id: expect.any(String), cell_id: expect.any(String) });
});

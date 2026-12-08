// @trace FR-NOTEBOOK-14 FR-NOTEBOOK-17 INV-NOTEBOOK-4
// [browser] Red (V.web-session, WEB-NOTEBOOK answer_controls_revision). Run: `cd web && npm run e2e -- notebook/answers`.
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

const LESSON = 'a1000000-0000-4000-8000-000000000001';

test('a choice answered in one click from a resumed lesson', async ({ page }) => {
  await page.goto(`/lessons/${LESSON}`);
  await page.getByRole('button', { name: 'Safety' }).first().click();
  await expect(page.getByRole('status').first()).toContainText(/correct|wrong/i);
});

test('a choice group traversed with the arrow keys posts nothing until Enter', async ({ page }) => {
  let posts = 0;
  await page.route('**/api/learner/events', async (route) => {
    // The answers only: the diagram views post `diagram_shown` when they show (WEB-NOTEBOOK FR-NOTEBOOK-17).
    if ((route.request().postDataJSON() as { events: { kind: string }[] }).events[0]?.kind === 'answer') posts += 1;
    await route.continue();
  });
  await page.goto(`/lessons/${LESSON}`);
  const group = page.getByRole('toolbar').first();
  await group.getByRole('button').first().focus();
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('ArrowDown');
  expect(posts).toBe(0);
  await page.keyboard.press('Enter');
  await expect.poll(() => posts).toBe(1);
});

test('a number answered by Enter', async ({ page }) => {
  await page.goto(`/lessons/${LESSON}`);
  await page.getByRole('spinbutton').first().fill('3');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('status').first()).toBeVisible();
});

test('a graph item submits its pairs and shows the reference', async ({ page }) => {
  await page.goto(`/lessons/${LESSON}`);
  await page.getByRole('button', { name: 'Submit' }).first().click();
  await expect(page.getByText(/reference/i).first()).toBeVisible();
});

test('axe reports no serious or critical issue on the answer controls', async ({ page }) => {
  await page.goto(`/lessons/${LESSON}`);
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')).toEqual([]);
});

test('the production CSP reports zero violations (WEB-DIAGRAM FR-DIAGRAM-14)', async ({ page }) => {
  const violations: string[] = [];
  await page.addInitScript(() => {
    (window as unknown as { __csp: string[] }).__csp = [];
    document.addEventListener('securitypolicyviolation', (e) => (window as unknown as { __csp: string[] }).__csp.push(e.violatedDirective));
  });
  await page.goto(`/lessons/${LESSON}`);
  violations.push(...(await page.evaluate(() => (window as unknown as { __csp: string[] }).__csp)));
  expect(violations).toEqual([]);
});

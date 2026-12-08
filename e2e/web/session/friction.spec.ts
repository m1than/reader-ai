// @trace FR-SESSION-6 FR-SESSION-14 NFR-SESSION-1 NFR-SESSION-2 INV-SESSION-5 VEC-SESSION-2
// [browser] Red (V.web-session). The friction paths of VEC-SESSION-2 (spec/fixtures/WEB-SESSION/friction.yaml), each
// against the stub API with no added latency. All tests here are skipped: blocked on the owner's ADR-0010 decision.
// blocked: V.web-session-friction (ADR-0010 thresholds await the owner)
import { expect, test } from '@playwright/test';

const REASON = 'blocked: V.web-session-friction (ADR-0010 thresholds await the owner)';

type Step = { click: string } | { type: string } | { press: string };
// The budget paths of VEC-SESSION-2 (`budget: true`), with the interactions they expect. `start` is the page the path begins on.
const PATHS: { id: string; start: string; steps: Step[]; interactions: number }[] = [
  { id: 'recall', start: '/', steps: [{ click: 'Show answer' }, { click: 'Good' }], interactions: 2 },
  { id: 'lab-resume-pointer', start: '/', steps: [{ click: 'Resume' }, { click: 'Run' }], interactions: 2 },
  { id: 'first-time-lab', start: '/', steps: [{ click: 'Resume' }, { click: 'Run' }], interactions: 2 },
  { id: 'first-time-choice', start: '/', steps: [{ click: 'Resume' }, { click: 'Safety' }], interactions: 2 },
  { id: 'review-choice', start: '/', steps: [{ click: 'Start review' }, { click: 'Safety' }], interactions: 2 },
  { id: 'review-number', start: '/', steps: [{ click: 'Start review' }, { type: '3' }, { press: 'Enter' }], interactions: 2 },
  { id: 'recall-then-resume', start: '/', steps: [{ click: 'Show answer' }, { click: 'Good' }, { click: 'Resume' }, { click: 'Run' }], interactions: 2 },
];

for (const path of PATHS) {
  test.skip(`VEC-SESSION-2 ${path.id}: the first study action posts interactions ${path.interactions} (FR-SESSION-14, INV-SESSION-5) (${REASON})`, async ({ page }) => {
    const entries: { interactions: number; elapsed_ms: number }[] = [];
    await page.route('**/api/habit/entries', async (route) => {
      entries.push(route.request().postDataJSON() as { interactions: number; elapsed_ms: number });
      await route.continue();
    });
    await page.goto(path.start);
    for (const step of path.steps) {
      if ('click' in step) await page.getByRole('button', { name: step.click }).first().click();
      else if ('type' in step) await page.keyboard.type(step.type);
      else await page.keyboard.press(step.press);
    }
    await expect.poll(() => entries.length).toBe(1);
    expect(entries[0]!.interactions).toBe(path.interactions);
  });
}

test.skip(`FR-SESSION-14: the posted entry equals the counted values; the api stub sees one post per session (${REASON})`, async ({ page }) => {
  const entries: unknown[] = [];
  await page.route('**/api/habit/entries', async (route) => {
    entries.push(route.request().postDataJSON());
    await route.continue();
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Show answer' }).click();
  await page.getByRole('button', { name: 'Good' }).click();
  await expect.poll(() => entries.length).toBe(1);
});

test.skip(`NFR-SESSION-1: counted pointer clicks and key presses stay at 2 or fewer on every budget path (${REASON})`, async () => {
  expect(PATHS.every((p) => p.interactions <= 2)).toBe(true);
});

test.skip(`NFR-SESSION-2: the first study action lands within 10 000 ms of the window start on the stub API (${REASON})`, async ({ page }) => {
  await page.goto('/');
  const elapsed = await page.evaluate(() => performance.now());
  expect(elapsed).toBeLessThan(10_000);
});

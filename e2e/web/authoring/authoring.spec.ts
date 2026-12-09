// @trace FR-AUTHORING-1 FR-AUTHORING-2 FR-AUTHORING-3 FR-AUTHORING-7 FR-AUTHORING-8 FR-AUTHORING-10 FR-AUTHORING-11 FR-AUTHORING-14 INV-AUTHORING-5
// [browser] WEB-AUTHORING's two owner screens in the built SPA behind the test server (production CSP): a learner
// reaches not-found with no authoring request; the owner reaches G1 from the course menu and G2 from the lesson page's
// "Review and publish" link; a stubbed waiting run is published after its confirm; `/api/events` fails, then answers,
// and the screen recovers. Every /api route is answered per test with page.route (the WEB-UI convention).
// Run on request: `cd web && npm run build && npm run build-storybook && npm run build-diagram && npm run e2e -- authoring/authoring`.
import { expect, test, type Page, type Route } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const notebook = JSON.parse(readFileSync(join(__dirname, '../../../spec/fixtures/WEB-NOTEBOOK/lesson-w01.ipynb'), 'utf8')) as unknown;
const SHA = '2'.repeat(64);
const owner = { id: '0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10', handle: 'ivan', role: 'owner', display_name: 'Ivan', consent: { evaluation: true, tuning: false } };
const learner = { ...owner, handle: 'anna', role: 'learner', display_name: 'Anna' };

const lesson = {
  lesson_id: 'w02',
  course_id: 'c-fixture',
  course_title: 'Fixture course',
  ordinal: 2,
  title: 'Fixture lesson W02',
  updated_at: '2026-11-23T09:00:00Z',
  latest_sha256: SHA,
};
const waitingRun = {
  run_id: 'run-1',
  lesson_id: 'w02',
  state: 'converged',
  cap_usd: '8.00',
  steps: [{ step: 1, stage: 'draft', model: 'm', cost_usd: '0.600000', duration_s: 1, reused: false }],
  spent_usd: '1.20',
  refusals: [],
  latest_sha256: SHA,
  error: null,
  g2_state: 'waiting',
  g2: { publishable: true, failing: [], labs_sha256: '3'.repeat(64), blocking_open: 0, prerequisites: null, withdrawn: 0 },
};

const json = (route: Route, status: number, body: unknown) =>
  route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });

/** Records every request under /api and answers the stubs; an unstubbed /api route answers 404. */
const stub = async (page: Page, answers: Record<string, (route: Route, method: string) => Promise<void>>) => {
  const log: string[] = [];
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    const key = `${route.request().method()} ${url.pathname}`;
    log.push(key);
    const hit = answers[key] ?? answers[url.pathname];
    if (hit) return hit(route, route.request().method());
    return json(route, 404, { error: 'not_found' });
  });
  return log;
};

const base = (answers: Record<string, (route: Route, method: string) => Promise<void>> = {}) => ({
  '/api/me': (route: Route) => json(route, 200, owner),
  '/api/lessons': (route: Route) => json(route, 200, { lessons: [lesson] }),
  '/api/lessons/w02': (route: Route) => json(route, 200, { lesson, revisions: [] }),
  '/api/lessons/w02/compile': (route: Route) => json(route, 200, waitingRun),
  '/api/compiles/run-1': (route: Route) => json(route, 200, waitingRun),
  [`/api/lessons/w02/revisions/${SHA}`]: (route: Route) => json(route, 200, notebook),
  ...answers,
});

test.describe('learner (INV-AUTHORING-5)', () => {
  test('both review paths show not-found and send no authoring request', async ({ page }) => {
    const log = await stub(page, base({ '/api/me': (route) => json(route, 200, learner) }));
    for (const path of ['/courses/c-fixture/sectors', '/compiles/run-1/review']) {
      await page.goto(path);
      await expect(page.getByRole('main')).toContainText(/not found/i);
    }
    expect(log.filter((k) => /\/api\/(courses|compiles)\//.test(k))).toEqual([]);
  });
});

test.describe('owner (FR-AUTHORING-1, -8)', () => {
  test('the course menu reaches G1 and the lesson page reaches G2 through Review and publish', async ({ page }) => {
    await stub(
      page,
      base({
        '/api/courses/c-fixture/sectors': (route) =>
          json(route, 200, { approved: null, proposals: [], lessons: [{ plan_lesson_id: 'L02', lesson_id: 'w02', title: 'Fixture lesson W02' }] }),
      }),
    );
    await page.goto('/lessons');
    await page.getByRole('button', { name: 'Actions for Fixture course' }).click();
    await page.getByRole('menuitem', { name: 'Review sectors' }).click();
    await expect(page).toHaveURL(/\/courses\/c-fixture\/sectors$/);
    await expect(page.getByText('No approved sectors yet')).toBeVisible();

    await page.goto('/lessons/w02');
    await page.getByRole('link', { name: 'Review and publish' }).click();
    await expect(page).toHaveURL(/\/compiles\/run-1\/review$/);
    await expect(page.getByRole('button', { name: 'Publish this revision' })).toBeEnabled();
  });

  test('publish on a waiting run: confirm, the stub answers 200, the page shows Published', async ({ page }) => {
    let published = false;
    await stub(
      page,
      base({
        '/api/compiles/run-1/publish': async (route, method) => {
          if (method !== 'POST') return json(route, 405, { error: 'method' });
          published = true;
          return json(route, 200, { published_sha256: SHA });
        },
      }),
    );
    await page.goto('/compiles/run-1/review');
    await page.getByRole('button', { name: 'Publish this revision' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Publish this revision' }).click();
    await expect(page.getByRole('main').getByText('Published')).toBeVisible();
    expect(published).toBe(true);
  });
});

test.describe('live wake-ups (FR-AUTHORING-11)', () => {
  test('/api/events fails, then answers, and the screen recovers without a reload', async ({ page }) => {
    let attempts = 0;
    let reads = 0;
    await stub(
      page,
      base({
        '/api/events': async (route) => {
          attempts += 1;
          if (attempts === 1) return route.fulfill({ status: 503, body: '' });
          return route.fulfill({ status: 200, contentType: 'text/event-stream', body: 'retry: 3000\n\n' });
        },
        '/api/compiles/run-1': (route) => {
          reads += 1;
          // A finished, not-publishable first read does not poll, so only the re-read after the reopened stream can
          // bring the screen to the waiting state.
          const first = { ...waitingRun, state: 'converged', g2_state: 'not_publishable', g2: { publishable: false, failing: [], blocking_open: 0 } };
          return json(route, 200, reads === 1 ? first : waitingRun);
        },
      }),
    );
    await page.goto('/compiles/run-1/review');
    await expect(page.getByText('The review did not pass, so this revision cannot be published.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Publish this revision' })).toBeEnabled({ timeout: 15_000 });
    expect(attempts).toBeGreaterThanOrEqual(2);
    expect(reads).toBeGreaterThanOrEqual(2);
  });
});

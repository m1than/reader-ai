// @trace FR-KBUI-4 FR-KBUI-1 FR-KBUI-2 FR-KBUI-3 INV-KBUI-1
// [browser] WEB-KB's /concepts in the built SPA behind WEB-UI's test server (production CSP; the owner's /api/me), in
// the auth-dark and auth-light projects at 1280, 1024 and 390 px: every state with axe, overflow, CSP and main#content
// checks, the focus outline, and the request log. `/api/kb/*` is answered per test with page.route from VEC-KBUI-1.
// Run on request: `cd web && npm run build && npm run build-storybook && npm run e2e -- kb/concepts`.
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page, type Route } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const WIDTHS = [1280, 1024, 390] as const;
type Batch = { id: string; lesson_id: string | null; lesson_title: string | null; created_at: string; concepts: number; aliases: number; edges: number };
type List = { version: number; batches: Batch[] };
const FX = JSON.parse(readFileSync(join(__dirname, '../../../spec/fixtures/WEB-KB/batches.json'), 'utf8')) as {
  empty: List;
  two: List;
  detail: unknown;
  detail_own: unknown;
  long: { id_chars: number; label_chars: number; source_chars: number };
  approved_with_drops: unknown;
  rejected: unknown;
};
const OWN = FX.two.batches[0]!; // lesson_id null: "Your own change"
const LESSON = FX.two.batches[1]!; // the Cyrillic lesson title
const LESSON_TITLE = LESSON.lesson_title!;
// The maximum-length detail of VEC-KBUI-1 (`long` gives the lengths): a 64-character id, a 200-character label and a
// 500-character source.
const longId = `con:${'a'.repeat(FX.long.id_chars - 4)}`;
const LONG = {
  id: OWN.id,
  concepts: [{ id: longId, label: `L${'l'.repeat(FX.long.label_chars - 1)}` }],
  aliases: [],
  edges: [{ concept_id: longId, requires_id: 'con:seed', source: `S${'s'.repeat(FX.long.source_chars - 1)}` }],
  dropped: [],
  restored: [],
};

type Reply = { status: number; body: unknown } | 'held' | (() => Promise<{ status: number; body: unknown }>);
type Stubs = { list: Reply | Reply[]; details?: Record<string, unknown>; decide?: Record<string, Reply> };
const json = (route: Route, r: { status: number; body: unknown }) =>
  route.fulfill({ status: r.status, contentType: 'application/json', body: JSON.stringify(r.body) });
const answer = async (route: Route, reply: Reply) => {
  if (reply === 'held') return; // never answered: the loading state
  await json(route, typeof reply === 'function' ? await reply() : reply);
};

/** Opens /concepts with the stubs; `list` as an array answers the n-th list request with its n-th entry (the last repeats). */
const open = async (page: Page, stubs: Stubs) => {
  const log: { method: string; path: string; body: unknown }[] = [];
  page.on('request', (r) => {
    const url = new URL(r.url());
    if (url.pathname.startsWith('/api/kb/')) log.push({ method: r.method(), path: url.pathname, body: r.method() === 'GET' ? null : r.postDataJSON() });
  });
  await page.addInitScript(() => {
    (window as unknown as { __csp: string[] }).__csp = [];
    document.addEventListener('securitypolicyviolation', (e) => (window as unknown as { __csp: string[] }).__csp.push(e.violatedDirective));
  });
  const lists = Array.isArray(stubs.list) ? stubs.list : [stubs.list];
  let n = 0;
  await page.route('**/api/kb/batches', (route) => answer(route, lists[Math.min(n++, lists.length - 1)]!));
  await page.route('**/api/kb/batches/*', (route) => {
    const id = decodeURIComponent(new URL(route.request().url()).pathname.split('/').pop()!);
    const d = stubs.details?.[id];
    return d === undefined ? json(route, { status: 404, body: { error: 'batch_not_found' } }) : json(route, { status: 200, body: d });
  });
  await page.route(/\/api\/kb\/batches\/[^/]+\/(approve|reject)$/, (route) => {
    const path = new URL(route.request().url()).pathname;
    const reply = stubs.decide?.[path];
    return reply === undefined ? json(route, { status: 500, body: { error: 'unexpected' } }) : answer(route, reply);
  });
  await page.goto('/concepts');
  await expect(page.getByRole('heading', { level: 1, name: 'Concepts to review' })).toBeVisible();
  const posts = () => log.filter((r) => r.method !== 'GET').map(({ path, body }) => ({ path, body }));
  return { log, posts };
};

const checks = async (page: Page) => {
  const axe = await new AxeBuilder({ page }).analyze();
  expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  expect(await page.evaluate(() => (window as unknown as { __csp: string[] }).__csp)).toEqual([]);
  expect(await page.locator('main#content').count()).toBe(1);
};

const review = (page: Page, title: string) => page.getByRole('button', { name: `Review ${title}`, exact: true });
const status = (page: Page) => page.locator('section.kb [role="status"]');
const path = (id: string, action: 'approve' | 'reject') => `/api/kb/batches/${id}/${action}`;
const withoutLesson: List = { version: 4, batches: [OWN] };
const withoutOwn: List = { version: 3, batches: [LESSON] };
const details = { [OWN.id]: FX.detail_own, [LESSON.id]: FX.detail };

for (const width of WIDTHS) {
  test.describe(`${width} px`, () => {
    test.beforeEach(async ({ page }) => page.setViewportSize({ width, height: 900 }));

    test('loading (FR-KBUI-1)', async ({ page }) => {
      const { posts } = await open(page, { list: 'held' });
      await expect(page.getByRole('status').filter({ hasText: 'Loading concepts' })).toHaveCount(1);
      await checks(page);
      expect(posts()).toEqual([]);
    });

    test('load error, then Retry (FR-KBUI-1)', async ({ page }) => {
      const { posts } = await open(page, { list: [{ status: 503, body: { error: 'unavailable' } }, { status: 200, body: FX.two }] });
      await expect(page.getByText('The concepts could not be loaded.')).toBeVisible();
      await checks(page);
      await page.getByRole('button', { name: 'Retry' }).click();
      await expect(review(page, LESSON_TITLE)).toBeVisible();
      await checks(page);
      expect(posts()).toEqual([]);
    });

    test('empty (FR-KBUI-1)', async ({ page }) => {
      const { posts } = await open(page, { list: { status: 200, body: FX.empty } });
      await expect(page.getByText('No concepts are waiting for review.')).toBeVisible();
      await expect(page.getByText('Registry version 0')).toBeVisible();
      await checks(page);
      expect(posts()).toEqual([]);
    });

    test('two batches; Tab from the heading shows the focus outline (FR-KBUI-1, FR-KBUI-4)', async ({ page }) => {
      const { posts } = await open(page, { list: { status: 200, body: FX.two } });
      await expect(page.getByRole('list', { name: 'Concepts to review' }).getByRole('listitem')).toHaveCount(2);
      await expect(page.getByText('3 concepts, 1 alias, 2 prerequisites')).toBeVisible();
      await expect(review(page, 'Your own change')).toHaveAttribute('aria-expanded', 'false');
      await checks(page);
      await page.getByRole('heading', { level: 1 }).focus();
      await page.keyboard.press('Tab');
      await expect(review(page, 'Your own change')).toBeFocused();
      const outline = await page.evaluate(() => {
        const s = getComputedStyle(document.activeElement as Element);
        return `${s.outlineWidth} ${s.outlineStyle}`;
      });
      expect(outline).toBe('2px solid');
      expect(posts()).toEqual([]);
    });

    test('the Cyrillic batch expanded with drops and a source (FR-KBUI-2)', async ({ page }) => {
      const { log } = await open(page, { list: { status: 200, body: FX.two }, details });
      await review(page, LESSON_TITLE).click();
      await expect(page.getByRole('button', { name: `Approve ${LESSON_TITLE}` })).toBeVisible();
      await expect(page.getByRole('button', { name: `Reject ${LESSON_TITLE}` })).toBeVisible();
      await expect(page.getByRole('heading', { name: 'Not applied if you approve' })).toBeVisible();
      await expect(page.getByText('Source (unverified, model-named):')).toBeVisible();
      await checks(page);
      // INV-KBUI-1: load and expansion send only GETs, one detail request per expansion.
      expect(log.map((r) => `${r.method} ${r.path}`)).toEqual(['GET /api/kb/batches', `GET /api/kb/batches/${LESSON.id}`]);
    });

    test('the maximum-length detail expanded (FR-KBUI-2)', async ({ page }) => {
      const { posts } = await open(page, { list: { status: 200, body: withoutLesson }, details: { [OWN.id]: LONG } });
      await review(page, 'Your own change').click();
      await expect(page.getByText(LONG.edges[0]!.source)).toBeVisible();
      await expect(page.locator('code').filter({ hasText: longId })).toBeVisible();
      await checks(page);
      expect(posts()).toEqual([]);
    });

    test('a busy row, then the approval with drops announced (FR-KBUI-3)', async ({ page }) => {
      let release: () => void = () => undefined;
      const held = new Promise<void>((r) => (release = r));
      const { posts } = await open(page, {
        list: [{ status: 200, body: FX.two }, { status: 200, body: withoutLesson }],
        details,
        decide: { [path(LESSON.id, 'approve')]: async () => (await held, { status: 200, body: FX.approved_with_drops }) },
      });
      await review(page, LESSON_TITLE).click();
      await page.getByRole('button', { name: `Approve ${LESSON_TITLE}` }).click();
      await expect(page.getByRole('button', { name: `Approve ${LESSON_TITLE}` })).toBeDisabled();
      await expect(page.getByRole('button', { name: `Reject ${LESSON_TITLE}` })).toBeDisabled();
      await checks(page);
      release();
      await expect(status(page)).toHaveText('Approved. Registry version 4. 2 items were not applied.');
      await expect(status(page)).toBeVisible();
      await expect(review(page, LESSON_TITLE)).toHaveCount(0);
      await expect(review(page, 'Your own change')).toBeFocused();
      await checks(page);
      expect(posts()).toEqual([{ path: path(LESSON.id, 'approve'), body: {} }]);
    });

    test('a rejection announced (FR-KBUI-3)', async ({ page }) => {
      const { posts } = await open(page, {
        list: [{ status: 200, body: FX.two }, { status: 200, body: withoutOwn }],
        details,
        decide: { [path(OWN.id, 'reject')]: { status: 200, body: FX.rejected } },
      });
      await review(page, 'Your own change').click();
      await page.getByRole('button', { name: 'Reject Your own change' }).click();
      await expect(status(page)).toHaveText('Rejected.');
      await expect(status(page)).toBeVisible();
      await expect(review(page, LESSON_TITLE)).toBeFocused();
      await checks(page);
      expect(posts()).toEqual([{ path: path(OWN.id, 'reject'), body: {} }]);
    });

    test('a decided batch (409) announced on the page (FR-KBUI-3)', async ({ page }) => {
      const { posts } = await open(page, {
        list: [{ status: 200, body: FX.two }, { status: 200, body: withoutLesson }],
        details,
        decide: { [path(LESSON.id, 'approve')]: { status: 409, body: { error: 'batch_decided' } } },
      });
      await review(page, LESSON_TITLE).click();
      await page.getByRole('button', { name: `Approve ${LESSON_TITLE}` }).click();
      await expect(status(page)).toHaveText('This batch is no longer waiting.');
      await expect(status(page)).toBeVisible();
      await expect(review(page, LESSON_TITLE)).toHaveCount(0);
      await checks(page);
      expect(posts()).toEqual([{ path: path(LESSON.id, 'approve'), body: {} }]);
    });

    test('an unreachable server (503) in the row (FR-KBUI-3)', async ({ page }) => {
      const { posts } = await open(page, {
        list: { status: 200, body: FX.two },
        details,
        decide: { [path(LESSON.id, 'reject')]: { status: 503, body: { error: 'unavailable' } } },
      });
      await review(page, LESSON_TITLE).click();
      await page.getByRole('button', { name: `Reject ${LESSON_TITLE}` }).click();
      await expect(page.getByText('Could not reach reader-ai. Try again.')).toBeVisible();
      await expect(page.getByRole('button', { name: `Reject ${LESSON_TITLE}` })).toBeEnabled();
      await expect(page.getByRole('button', { name: `Approve ${LESSON_TITLE}` })).toBeEnabled();
      await checks(page);
      expect(posts()).toEqual([{ path: path(LESSON.id, 'reject'), body: {} }]);
    });
  });
}

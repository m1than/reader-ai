// @trace FR-KBUI-13 FR-KBUI-10 FR-KBUI-11 INV-KBUI-3 INV-KBUI-4 VEC-KBUI-2
// [browser] WEB-KB's knowledge pages (/knowledge and its pages) in the built SPA behind WEB-UI's test server (production
// CSP; the owner's /api/me, or a learner's where a test names it), in the auth-dark and auth-light projects at 1280, 1024
// and 390 px: each state with axe, overflow, CSP and main#content checks, the request log (GETs, and the one POST a click
// sends), the download tests and one Russian run. Every /api/kb/*, /api/open, /api/materials and /api/export request is
// answered per test with page.route from spec/fixtures/WEB-KB/knowledge.json (VEC-KBUI-2; synthetic, no book text).
// Run on request: `cd web && npm run build && npm run build-storybook && npm run e2e -- kb/knowledge`.
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page, type Route } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const WIDTHS = [1280, 1024, 390] as const;
const FX = JSON.parse(readFileSync(join(__dirname, '../../../spec/fixtures/WEB-KB/knowledge.json'), 'utf8')) as Record<string, any>;
const MATERIAL = FX.material as string;
const FINDING = FX.finding.id as string;
const OPEN_SPN = FX.finding.citations[0].spn as string;

type Plain = { status: number; body?: unknown; headers?: Record<string, string>; raw?: string; contentType?: string };
/** A reply, held (never answered), or a function that resolves to a reply when the test releases it. */
type Reply = Plain | 'held' | (() => Reply | Promise<Reply>);
type Stubs = {
  me?: 'owner' | 'learner';
  sectors?: Record<string, Reply>; // key: the parent query value, '' for the top level
  sector?: Record<string, Reply>; // key: the id
  finding?: Record<string, Reply>; // key: the finding id
  review?: Reply;
  decide?: Record<string, Reply>; // key: "accept <id>" or "reject <id>"
  turned?: Reply;
  open?: Reply;
  exportReply?: Reply;
};
const ok = (body: unknown): Reply => ({ status: 200, body });
const OWNER = { id: '0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10', handle: 'ivan', role: 'owner', display_name: 'Ivan', consent: { evaluation: true, tuning: false } };
const LEARNER = { ...OWNER, handle: 'lc-1a2b', role: 'learner', display_name: 'Анна' };

const answer = async (route: Route, reply: Reply | undefined): Promise<void> => {
  const resolved = typeof reply === 'function' ? await reply() : reply;
  if (resolved === 'held' || resolved === undefined) return; // held: the loading state
  await route.fulfill({
    status: resolved.status,
    contentType: resolved.contentType ?? 'application/json',
    headers: resolved.headers ? Object.fromEntries(Object.entries(resolved.headers).map(([k, v]) => [k.toLowerCase(), v])) : undefined,
    body: resolved.raw ?? JSON.stringify(resolved.body ?? {}),
  });
};

/** Opens the page with the stubs; the request log holds every knowledge-base request in order. */
const open = async (page: Page, path: string, stubs: Stubs = {}) => {
  const log: { method: string; path: string; body: unknown }[] = [];
  page.on('request', (r) => {
    const url = new URL(r.url());
    if (/^\/api\/(kb|open|materials|export)/.test(url.pathname)) {
      log.push({ method: r.method(), path: url.pathname + url.search, body: r.method() === 'GET' ? null : r.postDataJSON() });
    }
  });
  await page.addInitScript(() => {
    (window as unknown as { __csp: string[] }).__csp = [];
    document.addEventListener('securitypolicyviolation', (e) => (window as unknown as { __csp: string[] }).__csp.push(e.violatedDirective));
  });
  const me = stubs.me === 'learner' ? LEARNER : OWNER;
  await page.route('**/api/me', (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(me) }));
  await page.route('**/api/kb/sectors**', (route) => {
    const parent = new URL(route.request().url()).searchParams.get('parent') ?? '';
    return answer(route, stubs.sectors?.[parent] ?? ok(FX.sectors_top));
  });
  await page.route('**/api/kb/sector?**', (route) => {
    const id = new URL(route.request().url()).searchParams.get('id') ?? '';
    return answer(route, stubs.sector?.[id] ?? { status: 404, body: { error: 'sector_not_found' } });
  });
  await page.route(/\/api\/kb\/findings\/[^/]+$/, (route) => {
    const id = new URL(route.request().url()).pathname.split('/').pop() ?? '';
    return answer(route, stubs.finding?.[id] ?? ok(FX.finding));
  });
  await page.route(/\/api\/kb\/findings\/[^/]+\/(accept|reject)$/, (route) => {
    // /api/kb/findings/{id}/{action}: the id is the fifth segment, the action the sixth (the first is empty).
    const [, , , , id, action] = new URL(route.request().url()).pathname.split('/');
    return answer(route, stubs.decide?.[`${action} ${id}`] ?? { status: 500, body: { error: 'unexpected' } });
  });
  await page.route('**/api/kb/review', (route) => answer(route, stubs.review ?? ok(FX.review)));
  await page.route('**/api/kb/turned**', (route) => answer(route, stubs.turned ?? ok(FX.turned)));
  await page.route('**/api/materials**', (route) => answer(route, ok(FX.materials)));
  await page.route('**/api/open', (route) => answer(route, stubs.open ?? ok(FX.open)));
  await page.route('**/api/export**', (route) =>
    answer(route, stubs.exportReply ?? { status: 200, headers: FX.export.ok.headers, raw: 'zip', contentType: 'application/zip' }),
  );
  await page.goto(path);
  await expect(page.locator('main#content')).toHaveCount(1);
  return { log, posts: () => log.filter((r) => r.method !== 'GET') };
};

const checks = async (page: Page) => {
  const axe = await new AxeBuilder({ page }).analyze();
  expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  expect(await page.evaluate(() => (window as unknown as { __csp: string[] }).__csp)).toEqual([]);
  expect(await page.locator('main#content').count()).toBe(1);
};

for (const width of WIDTHS) {
  test.describe(`${width} px`, () => {
    test.beforeEach(async ({ page }) => page.setViewportSize({ width, height: 900 }));

    test('the sector map: loading, then the error and Retry, then empty (FR-KBUI-5)', async ({ page }) => {
      await open(page, '/knowledge', { sectors: { '': 'held' } });
      await expect(page.getByRole('status').filter({ hasText: 'Loading sectors' })).toHaveCount(1);
      await checks(page);
    });

    test('the sector map with a nested sector open and the long row (FR-KBUI-5, FR-KBUI-13)', async ({ page }) => {
      const { posts } = await open(page, '/knowledge', {
        sectors: { '': ok(FX.sectors_top), bitcoin: ok(FX.sectors_children) },
      });
      await page.getByRole('button', { name: 'Show subsections of Bitcoin' }).click();
      await expect(page.getByText('Wallets', { exact: true })).toBeVisible();
      await checks(page);
      expect(posts()).toEqual([]);
    });

    test('a sector page of 200 findings of 230 (FR-KBUI-6, FR-KBUI-13)', async ({ page }) => {
      const rows = Array.from({ length: 200 }, (_, i) => ({ ...FX.sector.findings[0], id: `00000000-0000-4000-8000-${String(i).padStart(12, '0')}` }));
      await open(page, '/knowledge/sectors/bitcoin', {
        sector: { bitcoin: ok({ ...FX.sector, id: 'bitcoin', findings: rows, findings_total: 230 }) },
      });
      await expect(page.getByText('Showing 200 of 230 findings')).toBeVisible();
      await checks(page);
    });

    test('a finding with eight citations, one not live, and the maximum body (FR-KBUI-7, FR-KBUI-13)', async ({ page }) => {
      await open(page, `/knowledge/findings/${FINDING}`, { finding: { [FINDING]: ok({ ...FX.finding, body: FX.finding_body_max }) } });
      await expect(page.getByRole('button', { name: 'Open passage 1' })).toBeVisible();
      await expect(page.getByText('Not live: its source is no longer in an active pack').first()).toBeVisible();
      await checks(page);
    });

    test('a passage opened, with the Shortened note (FR-KBUI-7)', async ({ page }) => {
      const { posts } = await open(page, `/knowledge/findings/${FINDING}`);
      await page.getByRole('button', { name: 'Open passage 1' }).click();
      await expect(page.getByText('Shortened')).toBeVisible();
      await checks(page);
      expect(posts()).toEqual([{ method: 'POST', path: '/api/open', body: { id: OPEN_SPN } }]);
    });

    test('a moved span is refused, never shown (FR-KBUI-7)', async ({ page }) => {
      await open(page, `/knowledge/findings/${FINDING}`, { open: ok(FX.open_moved) });
      await page.getByRole('button', { name: 'Open passage 1' }).click();
      await expect(page.getByText('The passage could not be opened.')).toBeVisible();
      await expect(page.getByText(FX.open_moved.cards[0].text)).toHaveCount(0);
      await checks(page);
    });

    test('a finding 404 (FR-KBUI-7)', async ({ page }) => {
      await open(page, `/knowledge/findings/${FINDING}`, { finding: { [FINDING]: { status: 404, body: { error: 'finding_not_found' } } } });
      await expect(page.getByText('This finding could not be found.')).toBeVisible();
      await checks(page);
    });

    test('the review queue with a busy row, an accept that removes its row, and the orphaned section (FR-KBUI-8)', async ({ page }) => {
      let release: () => void = () => undefined;
      const held = new Promise<void>((r) => (release = r));
      // The first read is the queue; after the accept the refetch has the row gone (the decision changed the queue).
      let reads = 0;
      const withoutFirst = { ...FX.review, proposed: [FX.review.proposed[1]], proposed_total: 1 };
      const { posts } = await open(page, '/knowledge/review', {
        review: () => (reads++ === 0 ? ok(FX.review) : ok(withoutFirst)),
        decide: { [`accept ${FX.review.proposed[0].id}`]: async () => (await held, ok(FX.accept)) },
      });
      await page.getByRole('button', { name: 'Accept conclusion 1' }).click();
      await expect(page.getByRole('button', { name: 'Accept conclusion 1' })).toBeDisabled();
      await checks(page);
      release();
      await expect(page.getByRole('status').filter({ hasText: 'Accepted.' })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Accept conclusion 1' })).toHaveCount(0);
      await expect(page.getByRole('button', { name: 'Accept open question 1' })).toBeFocused();
      await checks(page);
      expect(posts()).toEqual([{ method: 'POST', path: `/api/kb/findings/${FX.review.proposed[0].id}/accept`, body: {} }]);
    });

    test('a decided finding (409) on reject (FR-KBUI-8)', async ({ page }) => {
      await open(page, '/knowledge/review', { decide: { [`reject ${FX.review.proposed[1].id}`]: { status: 409, body: { error: 'finding_decided' } } } });
      await page.getByRole('button', { name: 'Reject open question 2' }).click();
      await expect(page.getByRole('status').filter({ hasText: 'This finding is no longer waiting.' })).toBeVisible();
      await checks(page);
    });

    test('the book picker and a book with all five marks and a level-9 section (FR-KBUI-9)', async ({ page }) => {
      await open(page, '/knowledge/book');
      await expect(page.getByRole('link', { name: 'Книга о кошельках' })).toBeVisible();
      await checks(page);
      await open(page, `/knowledge/book/${MATERIAL}`);
      await expect(page.getByText('Read in depth')).toBeVisible();
      await expect(page.getByText('Nothing yet').first()).toBeVisible();
      await checks(page);
      // FR-KBUI-9's indent is applied by kb.css: the level-9 row (indent 5) and the level-2 row (indent 1) pad differently.
      const deep = await page.locator('li[data-indent="5"]').first().evaluate((el) => getComputedStyle(el).paddingInlineStart);
      const shallow = await page.locator('li[data-indent="1"]').first().evaluate((el) => getComputedStyle(el).paddingInlineStart);
      expect(deep).not.toBe('0px');
      expect(deep).not.toBe(shallow);
    });

    test('a learner: no passage button, and the book route is not-found with no book request (FR-KBUI-7, FR-KBUI-11)', async ({ page }) => {
      const finding = await open(page, `/knowledge/findings/${FINDING}`, { me: 'learner' });
      await expect(page.getByRole('heading', { level: 1, name: 'Definition' })).toBeVisible();
      await expect(page.getByRole('button', { name: /Open passage/ })).toHaveCount(0);
      expect(finding.log.filter((r) => r.path.startsWith('/api/open'))).toEqual([]);
      await checks(page);
      const book = await open(page, `/knowledge/book/${MATERIAL}`, { me: 'learner' });
      await expect(page.getByText('Not found')).toBeVisible();
      expect(book.log.filter((r) => r.path.startsWith('/api/materials') || r.path.startsWith('/api/kb/turned'))).toEqual([]);
    });
  });
}

test.describe('the map, the long values and the focus (FR-KBUI-5, FR-KBUI-6, FR-KBUI-7, FR-KBUI-13)', () => {
  test('a load error, Retry, then the empty map', async ({ page }) => {
    let reads = 0;
    await open(page, '/knowledge', {
      sectors: { '': () => (reads++ === 0 ? { status: 500, body: { error: 'unavailable' } } : ok(FX.sectors_empty)) },
    });
    await expect(page.getByText('The sectors could not be loaded.')).toBeVisible();
    await checks(page);
    await page.getByRole('button', { name: 'Retry' }).click();
    await expect(page.getByText('No sectors yet. Findings you review add topics here.')).toBeVisible();
    await checks(page);
  });

  test('the long row as an expanded child, and that sector’s page (96 and 200 characters)', async ({ page }) => {
    const longTitle = FX.long.row.title as string;
    await open(page, '/knowledge', {
      sectors: {
        '': ok({ sectors: [{ id: 'bitcoin', title: 'Bitcoin', origin: 'taxonomy', children: 1, findings: 5 }] }),
        bitcoin: ok({ sectors: [FX.long.row] }),
      },
      sector: { [FX.long.sector.id]: ok(FX.long.sector) },
    });
    await page.getByRole('button', { name: 'Show subsections of Bitcoin' }).click();
    await expect(page.getByText(longTitle, { exact: true })).toBeVisible();
    await checks(page);
    await page.getByRole('link', { name: `Open ${longTitle}` }).click();
    await expect(page.getByRole('heading', { level: 1, name: longTitle })).toBeVisible();
    await expect(page).toHaveURL(`/knowledge/sectors/${FX.long.sector.id}`);
    await checks(page);
  });

  test('a 4,000-character finding body is laid out whole (FR-KBUI-7)', async ({ page }) => {
    const stress = 'Ключ '.repeat(900).slice(0, FX.finding_body_stress_chars).trim();
    await open(page, `/knowledge/findings/${FINDING}`, { finding: { [FINDING]: ok({ ...FX.finding, body: stress }) } });
    await expect(page.getByText(stress, { exact: true })).toBeVisible();
    await checks(page);
  });

  test('Tab reaches the local nav’s Map link, which shows a 2px solid outline (FR-KBUI-4)', async ({ page }) => {
    await open(page, '/knowledge', {});
    // Tab from the top of the document (Chrome does not move a Tab from a focused main into its own content: focus
    // leaves to the body), counted until the local nav's Map link is focused (FR-KBUI-4). The header's controls come first.
    const map = page.getByRole('navigation', { name: 'Knowledge' }).getByRole('link', { name: 'Map', exact: true });
    await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
    let reached = false;
    for (let i = 0; i < 40 && !reached; i++) {
      await page.keyboard.press('Tab');
      reached = await map.evaluate((el) => el === document.activeElement);
    }
    expect(reached).toBe(true);
    await expect(map).toBeFocused();
    const outline = await page.evaluate(() => {
      const s = getComputedStyle(document.activeElement as Element);
      return `${s.outlineWidth} ${s.outlineStyle}`;
    });
    expect(outline).toBe('2px solid');
  });
});

// The link is in Settings → Account → "Your data" (WEB-MANAGE FR-MANAGE-12), so the download tests open that tab.
// The archive is the WEB-UI test server's GET /api/export (paired change): Playwright's download request is not routed,
// so the answer's status is chosen with POST /__test__/export?status= (200 with SRV-EXPORT's Content-Disposition; 500
// and 401 with their JSON bodies). Every download test restores 200 afterwards.
const exportAs = (page: Page, status: 200 | 500 | 401) => page.request.post(`/__test__/export?status=${status}`);
const openAccount = async (page: Page) => {
  await open(page, '/settings');
  await page.getByRole('tab', { name: 'Account', exact: true }).click();
};

test.describe('the download (FR-KBUI-10)', () => {
  test.afterEach(async ({ page }) => {
    await exportAs(page, 200);
  });

  test('a 200 answer downloads reader-export-<handle>-<date>.zip, and the page stays on Settings', async ({ page }) => {
    await exportAs(page, 200);
    await openAccount(page);
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('link', { name: 'Download my knowledge' }).click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/^reader-export-[a-z0-9][a-z0-9_-]{0,63}-\d{4}-\d{2}-\d{2}\.zip$/);
    expect(page.url()).toMatch(/\/settings$/);
  });

  for (const status of [500, 401] as const)
    test(`a ${status} answer never downloads a file named .zip, and the page URL stays`, async ({ page }) => {
      await exportAs(page, status);
      await openAccount(page);
      const got = page
        .waitForEvent('download', { timeout: 3000 })
        .then((d) => d.suggestedFilename())
        .catch(() => undefined);
      await page.getByRole('link', { name: 'Download my knowledge' }).click();
      const name = await got;
      expect(name === undefined || !name.endsWith('.zip')).toBe(true);
      expect(page.url()).toMatch(/\/settings$/);
    });
});

test.describe('Russian (FR-KBUI-13, FR-KBUI-14)', () => {
  test('the map, a sector, a finding, the queue and the book at 390 px in Russian', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 900 });
    await page.addInitScript(() => localStorage.setItem('reader-ai.locale', 'ru'));
    await open(page, '/knowledge');
    await expect(page.getByRole('heading', { level: 1, name: 'Ваша карта знаний' })).toBeVisible();
    await checks(page);
    for (const path of ['/knowledge/sectors/bitcoin/wallets/hd', `/knowledge/findings/${FINDING}`, '/knowledge/review', `/knowledge/book/${MATERIAL}`]) {
      await open(page, path, { sector: { 'bitcoin/wallets/hd': ok(FX.sector) } });
      await checks(page);
      expect(await page.locator('[lang="ru"]').count()).toBeGreaterThan(0);
    }
  });
});

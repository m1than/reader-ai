// The vertical slice as the owner (V.live; e2e/live/slice.sh → verify-all.sh --slice → web_live.py --owner).
// Steps are chosen by READER_SLICE_STEPS (comma-separated); each test skips unless its step is listed:
//   routes   sign in as the owner (bootstrap + CDP virtual passkey), then the owner routes answer: materials, search,
//            course import (409 no_material before an import), compile/ask/run on unknown ids (404). Spends nothing.
//            Once the material is imported, the course POST creates the course and its lessons: that is the
//            owner's G1 approval (SRV-PIPELINE FR-PIPELINE-1); it is idempotent, so reruns change nothing.
//   import   the pilot material is imported (polls GET /api/materials); page, span and outline counts.
//   embed    search.embed has finished: polls POST /api/search until it returns hits; minutes from this test's start.
//   bench    questions-v2 (40) through POST /api/search, k 10: recall@1/@10, MRR, latency. Spends nothing.
//   compile  imports the course (G1), compiles L02 (POST /api/lessons/{id}/compile), polls GET /api/compiles/{run}.
//   lesson   opens the compiled L02: screenshot, one lab cell run in the kernel, citations rendered.
//   tutor    three questions through the Ask panel; latency and grounded per question.
//   ui       WEB-UI FR-UI-10/-11 and WEB-NOTEBOOK FR-NOTEBOOK-11 on the real L02 at 1280, 1024 and 390 px: axe
//            (serious and critical) on the list and the lesson, no horizontal scroll, prose type and column, the
//            skip link and the contents (toggle at 390, column at 1280 and 1024, an entry focuses its cell). Review
//            screenshots (sign-in, list, L02 parts, not-found) go to READER_LIVE_OUT/ui. Spends nothing (no Run, no Ask).
//   auth     SRV-AUTH FR-AUTH-19..21 on the running stack: the sign-in and bootstrap pages at 1280, 1024 and 390 px
//            (axe, overflow, the button's focus outline; screenshots to READER_LIVE_OUT/auth), then slice.live.ts's
//            sign-out and sign-in sequence for the owner with the same CDP virtual passkey (/api/me 401, then 200).
//            Spends nothing.
//   signup   SRV-AUTH FR-AUTH-32 [live] (ADR-0031): the stack's sign-up mode equals the one web_live.py derived from
//            reader.yaml with FR-AUTH-23's rule (READER_SIGNUP_EXPECTED). In `off`, one assertion that the page and
//            both POSTs are 404. In `open`, a second browser context with its own CDP virtual passkey signs up a
//            run-generated `lc-<8 hex>`, sees `pending`, then `pending_approval` at sign-in; the owner (signed in again,
//            so the session is recent) approves it on the Sign-ups screen; it signs in as a learner; a second
//            run-generated request is rejected on the screen. The run's handles and ids go to
//            READER_LIVE_OUT/signup-created.json; web_live.py deletes exactly those accounts by id afterwards. SKIP
//            only when the pending cap is full or the first options call answers 429 rate_limited. Spends nothing.
//   manage   WEB-MANAGE [live] (FR-MANAGE-2, -3, -8; INV-MANAGE-2): a run-generated scratch course `lc-manage-<8 hex>`
//            with one never-compiled lesson is imported onto the pilot material (POST /api/pipeline/courses, no
//            compile); on `/` the owner renames it, archives it and undoes that, archives it again and unarchives it
//            from "Archived (n)", deletes it with typed confirmation, then restores it on Settings → Data. The
//            configured learner `live-check` (one session row web_live.py creates and deletes by id; no passkey)
//            gets 404 on every route of that course and lesson and 403 `owner_only` on the owner-only collections,
//            and sees no owner control. The step ends by deleting the course again; its plan id goes to
//            READER_LIVE_OUT/manage-created.json first, and web_live.py removes exactly that course's rows by plan
//            id afterwards (the audit rows stay: SRV-EVENTS keeps them append-only, ids only). Needs the pilot
//            material imported. Spends nothing.
//   session  WEB-SESSION NFR-SESSION-2 [live]: the home's step must be `resume` (else `precondition: due card` or
//            `precondition: offered route`, nothing driven); then Resume and Run in the browser, and the deltas of
//            GET /api/habit/metrics `first_action.count` and `first_action.within_nfr` are +1 each. Run it alone with
//            e2e/live/session.sh. Spends nothing.
//   tutor-bench  SRV-TUTOR's bench (VEC-TUTOR-7): questions-v2 with v03 → t01 (40) over the HTTP API; ≈ $1.9, the
//            driver stops before a question that could take the recorded spend over $12 (40 × question_cap_usd).
//            READER_TUTOR_BENCH_DRY=1: only the predictor (POST /api/find) for the 40, no question asked, $0.
//            READER_TUTOR_BENCH_FRAMING=off|all (slice.sh --tutor-bench-framing): checks the course's goal state before
//            the first ask (off: no goal versions; all: the approved synthetic version is current), and each run writes
//            goal-sidecar-<stamp>.json beside its record file (ids, integers, booleans and states only).
//            The UTC-day guard stops a run before any ask on a later UTC date (stoppedBy utc_day).
//   tutor-bench-goal  NFR-TUTOR-3 (goal_tutor_revision), $0, run alone: precondition (no goal versions, no draft, no
//            re-ask), then approves READER_TUTOR_BENCH_GOAL (slice.sh --tutor-bench-goal) with consent.tutor, and writes
//            approve-goal.json to the bench directory once both the POST and the GET succeed.
//   tutor-bench-restore  $0, run alone in a FRESH invocation (DELETE /api/goal needs a session under 600 s old). It
//            deletes the goal only when approve-goal.json exists and the course holds exactly that synthetic version
//            (bench-goal.ts restoreGuard). Otherwise it writes restore-goal.json {deleted: false} and deletes nothing.
//            A re-run after success (restore-goal.json deleted: true, versions []) exits 0 and writes nothing.
// Written: READER_LIVE_OUT/slice-results.json with numbers, states and ids only — never book text, a question, a
// snippet or an answer. Screenshots go to READER_LIVE_OUT/screenshots and READER_LIVE_OUT/ui, and the `ui` step also
// writes the L02 revision, the lesson list and the tutor history (they hold book text and questions) to
// READER_LIVE_OUT/ui/data for a local replay; slice.sh refuses an OUT inside the repository, so none of it is
// committed.
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type APIRequestContext, type BrowserContext, type CDPSession, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import {
  benchSet, FIND_BUDGET, findPages, hitsGold, mayAsk, mayAskWithPending, mergeRuns, outcomeOf, pendingRecord, recordsFile, SPEND_CAP_USD, summary,
  summaryFile, type BenchHeader, type BenchRecord,
} from '../../../web/src/tutor/bench.ts';
import {
  APPROVE_FILE, framingPrecondition, goalPrecondition, isOpen, refusedName, RESTORE_FILE, restoreGuard, runStamp, sha256Hex,
  sidecarName, statementSha, utcDayOpen, type ApproveRecord, type GoalPage,
} from './bench-goal.ts';

const OUT = resolve(process.env.READER_LIVE_OUT ?? 'out');
const SHOTS = resolve(OUT, 'screenshots');
mkdirSync(SHOTS, { recursive: true });
const STEPS = new Set((process.env.READER_SLICE_STEPS ?? 'routes').split(',').map((s) => s.trim()));
const LESSON_PLAN_ID = 'L02';
const MATERIAL_ID = 'bashir-2025';
const NIL = '00000000-0000-4000-8000-000000000000';
const TERMINAL = new Set(['converged', 'open_findings', 'budget_exhausted', 'stage_failed']);
// The agent's own questions about L02's topic (chapter 2); the first comes from SRV-TUTOR's bench-fixed.yaml (t01).
const TUTOR_EXTRA = [
  'Что в этой главе понимается под децентрализацией и зачем она нужна?',
  'Какие уровни или способы децентрализации системы описаны в этой главе?',
];

type Plan = { material: { sha256: string } };
type Question = { id: string; chapter: number; gold_pages: number[]; question: string };
type Hit = { page: number };

const plan = (): Plan => JSON.parse(readFileSync(process.env.READER_SLICE_PLAN ?? '', 'utf-8')) as Plan;
const questions = (): Question[] => JSON.parse(readFileSync(process.env.READER_SLICE_QUESTIONS ?? '', 'utf-8')) as Question[];
// SRV-TUTOR's bench-fixed.yaml (t01), written by web_live.py's slice_inputs
const fixedQuestions = (): Question[] => JSON.parse(readFileSync(process.env.READER_SLICE_TUTOR_FIXED ?? '', 'utf-8')) as Question[];
const only = (step: string) => test.skip(!STEPS.has(step), `step ${step} not requested`);
const now = () => performance.now();
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

const results: Record<string, unknown> = { steps: [...STEPS] };
let context: BrowserContext;
let page: Page;
let api: APIRequestContext;
let cdp: CDPSession;
let lessonId = '';
let courseId = '';

const shot = async (name: string) => page.screenshot({ path: resolve(SHOTS, `${name}.png`), fullPage: true });
const post = (path: string, data: unknown) => api.post(path, { data, headers: { Origin: new URL(test.info().project.use.baseURL!).origin } });
const search = async (q: string, k = 10) => {
  const res = await post('/api/search', { q, k, material: plan().material.sha256 });
  expect(res.status()).toBe(200);
  return (await res.json()) as { results: Hit[]; degraded: boolean };
};

// The goal steps' helpers: GET /api/goal for the bench course, and the bench directory (READER_TUTOR_BENCH_DIR or OUT).
const goalGet = async (): Promise<GoalPage> => {
  const res = await api.get(`/api/goal?course_id=${courseId}`);
  expect(res.status(), 'GET /api/goal').toBe(200);
  return (await res.json()) as GoalPage;
};
const benchDir = () => resolve(process.env.READER_TUTOR_BENCH_DIR || OUT);
const readJsonOr = <T,>(file: string): T | null => (existsSync(file) ? (JSON.parse(readFileSync(file, 'utf-8')) as T) : null);

const ensureLesson = async () => {
  if (lessonId) return;
  const res = await post('/api/pipeline/courses', plan());
  expect(res.status(), 'course import (G1)').toBe(200);
  const body = (await res.json()) as { course_id: string; lessons: { plan_lesson_id: string; lesson_id: string }[] };
  courseId = body.course_id;
  lessonId = body.lessons.find((l) => l.plan_lesson_id === LESSON_PLAN_ID)!.lesson_id;
  results.course = { course_id: body.course_id, lessons: body.lessons.length, l02_lesson_id: lessonId };
};

test.describe.configure({ mode: 'serial' });

test.beforeAll(async ({ browser }) => {
  // WEB-UI FR-UI-30: the live checks read the English interface whatever the host's language (the contexts made
  // later in this file pass the same locale).
  context = await browser.newContext({ ignoreHTTPSErrors: false, locale: 'en-US' });
  page = await context.newPage();
  api = page.request;
  cdp = await context.newCDPSession(page);
  await cdp.send('WebAuthn.enable', { enableUI: false });
  await cdp.send('WebAuthn.addVirtualAuthenticator', {
    options: {
      protocol: 'ctap2', ctap2Version: 'ctap2_1', transport: 'internal', hasResidentKey: true,
      hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true,
      defaultBackupEligibility: true, defaultBackupState: true,
    },
  });
});

// After every test, so a later timeout or kill keeps the numbers already measured (e.g. after the compile spend).
const save = () => writeFileSync(resolve(OUT, 'slice-results.json'), `${JSON.stringify(results, null, 2)}\n`);
test.afterEach(save);

test.afterAll(async () => {
  save();
  await softDeleteScratch().catch(() => undefined); // step `manage`: web_live.py removes the rows either way
  await context.close();
});

// Session mode (web_live.py, the owner already has a passkey): one id-only session row, handed over as the cookie
// value through the environment only; no bootstrap, no virtual passkey, the owner's credentials untouched.
const SESSION = process.env.READER_SESSION ?? '';

test('owner passkey registration through the bootstrap page', async () => {
  if (SESSION) {
    const baseURL = test.info().project.use.baseURL!;
    await context.addCookies([{ name: '__Host-reader_session', value: SESSION, url: baseURL, secure: true, httpOnly: true, sameSite: 'Lax' }]);
    await page.goto('/');
    const me = await api.get('/api/me');
    expect(me.status(), 'the id-only owner session signs in').toBe(200);
    expect(((await me.json()) as { role: string }).role).toBe('owner');
    return;
  }
  const token = process.env.READER_BOOTSTRAP_TOKEN ?? '';
  expect(token.length, 'web_live.py hands a bootstrap token').toBeGreaterThan(20);
  await page.goto('/api/auth/signin');
  await page.evaluate((t) => history.replaceState(null, '', `/api/auth/bootstrap#${t}`), token);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Register your passkey' })).toBeVisible();
  expect(page.url(), 'passkey.js clears the fragment').not.toContain('#');
  await page.getByRole('button', { name: 'Create your passkey' }).click(); // SRV-AUTH FR-AUTH-19 (was "Register passkey")
  await page.waitForURL((u) => u.pathname === '/', { timeout: 30_000 });
  const me = await api.get('/api/me');
  expect(me.status()).toBe(200);
  expect(((await me.json()) as { role: string }).role).toBe('owner');
});

test('routes: the owner API answers before any spend', async () => {
  only('routes');
  const materials = await api.get('/api/materials');
  expect(materials.status()).toBe(200);
  const listed = ((await materials.json()) as { materials: { id: string; status: string }[] }).materials;
  const material = listed.find((m) => m.id === MATERIAL_ID);
  expect(material, 'bashir-2025 declared in reader.yaml').toBeTruthy();
  const s = await search('децентрализация');
  const course = await post('/api/pipeline/courses', plan());
  const imported = material!.status === 'imported';
  expect(course.status(), 'course import: 200 after an import, 409 no_material before').toBe(imported ? 200 : 409);
  expect((await post(`/api/lessons/${NIL}/compile`, {})).status()).toBe(404);
  expect((await api.get(`/api/compiles/${NIL}`)).status()).toBe(404);
  expect((await post(`/api/lessons/${NIL}/ask`, { question: 'test?' })).status()).toBe(404);
  expect((await post('/api/search', { q: '' })).status()).toBe(400);
  results.routes = { material_status: material!.status, search_hits: s.results.length, search_degraded: s.degraded, course_import: course.status() };
});

test('import: the pilot material is imported', async () => {
  only('import');
  test.setTimeout(10 * 60_000);
  let row: Record<string, unknown> | undefined;
  for (const deadline = now() + 9 * 60_000; now() < deadline; await sleep(5_000)) {
    const listed = ((await (await api.get('/api/materials')).json()) as { materials: Record<string, unknown>[] }).materials;
    row = listed.find((m) => m.id === MATERIAL_ID);
    if (row && (row.status === 'imported' || row.status === 'dead')) break; // store.api_status's terminal states
  }
  results.import = {
    status: row?.status, converter_version: row?.converter_version, page_count: row?.page_count,
    span_count: row?.span_count, outline_count: row?.outline_count, pages_without_text: row?.pages_without_text,
  };
  expect(row?.status).toBe('imported');
});

test('embed: search.embed finished (search returns hits)', async () => {
  only('embed');
  test.setTimeout(80 * 60_000);
  const t0 = now();
  let hits = 0;
  for (const deadline = t0 + 75 * 60_000; now() < deadline; await sleep(30_000)) {
    hits = (await search('децентрализация')).results.length;
    if (hits > 0) break;
  }
  results.embed = { minutes_waited: +((now() - t0) / 60_000).toFixed(2), first_hits: hits };
  expect(hits).toBeGreaterThan(0);
});

test('bench: questions-v2 recall through POST /api/search', async () => {
  only('bench');
  test.setTimeout(20 * 60_000);
  const qs = questions();
  let at1 = 0, at10 = 0, rr = 0, degraded = 0;
  const ms: number[] = [];
  const perQuestion: { id: string; rank: number | null }[] = [];
  for (const q of qs) {
    const t = now();
    const r = await search(q.question, 10);
    ms.push(now() - t);
    if (r.degraded) degraded += 1;
    const idx = r.results.findIndex((h) => q.gold_pages.includes(h.page));
    perQuestion.push({ id: q.id, rank: idx < 0 ? null : idx + 1 });
    if (idx === 0) at1 += 1;
    if (idx >= 0) { at10 += 1; rr += 1 / (idx + 1); }
  }
  ms.sort((a, b) => a - b);
  results.bench = {
    questions: qs.length, hits_at_10: at10, recall_at_1: +(at1 / qs.length).toFixed(3),
    recall_at_10: +(at10 / qs.length).toFixed(3), mrr: +(rr / qs.length).toFixed(3), degraded,
    p50_ms: Math.round(ms[Math.floor(ms.length / 2)]!), p95_ms: Math.round(ms[Math.ceil(ms.length * 0.95) - 1]!),
    ranks: perQuestion,
  };
});

test('compile: L02 through the API until a terminal state', async () => {
  only('compile');
  test.setTimeout(75 * 60_000);
  await ensureLesson();
  const t0 = now();
  const started = await post(`/api/lessons/${lessonId}/compile`, {});
  expect(started.status(), 'compile accepted').toBe(202);
  const runId = ((await started.json()) as { run_id: string }).run_id;
  let status: Record<string, unknown> = {};
  for (const deadline = t0 + 70 * 60_000; now() < deadline; await sleep(15_000)) {
    status = (await (await api.get(`/api/compiles/${runId}`)).json()) as Record<string, unknown>;
    if (TERMINAL.has(String(status.state))) break;
  }
  const g2 = (status.g2 ?? null) as { publishable?: boolean; failing?: string[]; blocking_open?: number } | null;
  results.compile = {
    run_id: runId, state: status.state, wall_s: Math.round((now() - t0) / 1000), spent_usd: status.spent_usd,
    cap_usd: status.cap_usd, refusals: status.refusals,
    steps: (status.steps as Record<string, unknown>[] | undefined)?.map((s) => ({
      step: s.step, stage: s.stage, model: s.model, cost_usd: s.cost_usd, duration_s: s.duration_s, reused: s.reused, status: s.status,
    })),
    g2: g2 ? { publishable: g2.publishable, failing: g2.failing, blocking_open: g2.blocking_open } : null,
  };
  const meta = (await (await api.get(`/api/lessons/${lessonId}`)).json()) as { revisions: { sha256: string; cell_count: number }[] };
  const latest = meta.revisions[0];
  if (latest) {
    const nb = (await (await api.get(`/api/lessons/${lessonId}/revisions/${latest.sha256}`)).json()) as {
      cells: { cell_type: string; metadata?: { reader?: { kind?: string; finding?: { blocking?: boolean } } } }[];
    };
    const kinds = nb.cells.map((c) => c.metadata?.reader?.kind ?? c.cell_type);
    const count = (k: string) => kinds.filter((x) => x === k).length;
    results.lesson_revision = {
      sha256: latest.sha256, cells: nb.cells.length, explain: count('explain'), lab: count('lab'),
      open_findings: count('open'),
      blocking_open: nb.cells.filter((c) => c.metadata?.reader?.kind === 'open' && c.metadata.reader.finding?.blocking).length,
    };
  }
  expect(TERMINAL.has(String(status.state)), `terminal state (got ${String(status.state)})`).toBe(true);
  expect(status.state).not.toBe('stage_failed');
});

const lab = () => page.locator('.lab').first();

test('lesson: L02 renders, a lab cell runs, citations render', async () => {
  only('lesson');
  test.setTimeout(5 * 60_000);
  await ensureLesson();
  await page.goto(`/lessons/${lessonId}`);
  await expect(page.locator('h1, h2').first()).toBeVisible({ timeout: 30_000 });
  await shot('slice-01-l02-notebook');
  const refs = page.locator('ol.references li');
  const references = await refs.count();
  const labs = await page.locator('.lab').count();
  results.lesson = { references, labs };
  expect(references, 'span citations render as references').toBeGreaterThan(0);
  expect(labs, 'the lesson has a lab cell').toBeGreaterThan(0);
  await lab().scrollIntoViewIfNeeded();
  const t = now();
  await lab().getByRole('button', { name: 'Run', exact: true }).click();
  // Scoped to the run-state status (WEB-NOTEBOOK FR-NOTEBOOK-9): an output reading exactly "done" must not match.
  const label = lab().getByRole('status').filter({ hasText: /^(done|error|timed out)$/ });
  await expect(label).toBeVisible({ timeout: 120_000 });
  const state = (await label.first().textContent())?.trim();
  const outputs = await lab().locator('.outputs').innerText().catch(() => '');
  results.lesson = { references, labs, lab_state: state, lab_output_chars: outputs.length, lab_run_s: +((now() - t) / 1000).toFixed(1) };
  await shot('slice-02-l02-lab-run');
  expect(state).toBe('done');
  expect(outputs.length).toBeGreaterThan(0);
});

test('tutor: three questions through the Ask panel', async () => {
  only('tutor');
  test.setTimeout(6 * 60_000);
  await ensureLesson();
  if (!page.url().includes(lessonId)) await page.goto(`/lessons/${lessonId}`);
  const panel = page.getByRole('region', { name: 'Tutor' });
  // Design pass (SRV-TUTOR FR-TUTOR-11): the panel is closed by default; the lesson toolbar opens it.
  if (!(await panel.isVisible())) await page.locator('.lesson-toolbar').getByRole('button', { name: 'Ask the tutor' }).click({ timeout: 30_000 });
  await expect(panel).toBeVisible({ timeout: 30_000 });
  // t01 replaces questions-v2 v03, whose premise the book does not support (SRV-TUTOR VEC-TUTOR-7, 2026-11-23)
  const t01 = fixedQuestions()[0]!;
  type Asked = { n: number; question_id: string | null; ask_status: number; latency_s: number | null;
    state: string | null; grounded: boolean | null; error_code: string | null };
  const asked: Asked[] = [];
  const waiting = panel.getByText('The tutor is answering…');
  for (const [i, q] of [t01.question, ...TUTOR_EXTRA].entries()) {
    await panel.getByLabel('Ask the tutor').fill(q);
    const t = now();
    // This question's own POST, not the previous answer still on screen (deep-reviewer, 2026-11-23).
    const posted = page.waitForResponse((r) => r.request().method() === 'POST' && /\/api\/lessons\/[^/]+\/ask$/.test(r.url()));
    await panel.getByRole('button', { name: 'Ask' }).click();
    const res = await posted;
    const qid = res.status() === 202 ? ((await res.json()) as { question_id: string }).question_id : null;
    const entry: Asked = { n: i + 1, question_id: qid, ask_status: res.status(), latency_s: null, state: null, grounded: null, error_code: null };
    asked.push(entry);
    if (!qid) continue;
    // Server TTL is 600 s (tutor params); spike tutor-call measured 1.5–3.5 s per call, so 180 s is generous.
    await expect(waiting).toBeHidden({ timeout: 180_000 });
    // The panel polls on a 1/2/5 s backoff, so these latencies are quantised up to about 5 s (upper bounds).
    entry.latency_s = +((now() - t) / 1000).toFixed(1);
    const st = (await (await api.get(`/api/lessons/${lessonId}/questions/${qid}`)).json()) as {
      state: string; grounded?: boolean | null; error_code?: string | null;
    };
    Object.assign(entry, { state: st.state, grounded: st.grounded ?? null, error_code: st.error_code ?? null });
    if (i === 0) await shot('slice-03-tutor-answer');
  }
  const latencies = asked.flatMap((a) => (a.latency_s === null ? [] : [a.latency_s])).sort((a, b) => a - b);
  results.tutor = {
    asked,
    grounded_rate: +(asked.filter((q) => q.grounded === true).length / asked.length).toFixed(3),
    p95_latency_s: latencies.length ? latencies[Math.ceil(latencies.length * 0.95) - 1] : null,
    latency_note: 'UI wall time from click to the answering notice clearing; quantised by the 1/2/5 s poll',
    cost_per_question_usd: null, // no allowed interface exposes the tutor's agent_spend rows
  };
  expect(asked.every((q) => q.state === 'answered')).toBe(true);
});

const WIDTHS = [1280, 1024, 390] as const;

test('ui: review screenshots and axe at 1280, 1024 and 390 px', async ({ browser }) => {
  only('ui');
  test.setTimeout(10 * 60_000);
  await ensureLesson();
  const dir = resolve(OUT, 'ui');
  mkdirSync(resolve(dir, 'data'), { recursive: true });
  const meta = (await (await api.get(`/api/lessons/${lessonId}`)).json()) as { lesson: { latest_sha256: string | null } };
  const sha = meta.lesson.latest_sha256;
  const lessonsText = await (await api.get('/api/lessons')).text();
  writeFileSync(resolve(dir, 'data', 'lessons.json'), lessonsText);
  type Listed = { lesson_id: string; course_id: string; course_title: string; title: string; latest_sha256: string | null };
  const listed = (JSON.parse(lessonsText) as { lessons: Listed[] }).lessons;
  const unpublished = listed.find((x) => !x.latest_sha256);
  const l02Title = listed.find((x) => x.lesson_id === lessonId)?.title ?? '';
  writeFileSync(resolve(dir, 'data', 'lesson.json'), JSON.stringify(meta));
  if (sha) writeFileSync(resolve(dir, 'data', 'revision.json'), await (await api.get(`/api/lessons/${lessonId}/revisions/${sha}`)).text());
  writeFileSync(resolve(dir, 'data', 'questions.json'), await (await api.get(`/api/lessons/${lessonId}/questions`)).text());
  const axe: Record<string, string[]> = {};
  const signinAxe: Record<string, string[]> = {}; // SRV-AUTH's own page: recorded only (follow-up amendment)
  type Layout = {
    overflow_px: number; widest_p_px: number; p_font_size: string; p_line_height: string; p_font_family: string; h1_px: string;
    h1_family: string; chars_per_line_median: number | null; title_lang: string | null; markdown_lang: string | null;
    output_lang: string | null; output_present: boolean; td_hyphens: string | null;
    td_overflow_wrap: string | null; toolbar_button_radius: string | null; toolbar_button_height: number | null;
    lab_px: number | null; header_px: number | null;
  };
  const layout: Record<string, Layout> = {};
  const serious = (r: { violations: { impact?: string | null; id: string; nodes: unknown[] }[] }) =>
    r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => `${v.id}:${v.nodes.length}`);
  // WEB-UI FR-UI-10: no horizontal page scroll, prose column, type, no serious or critical axe issue.
  const check = async (name: string) => {
    axe[name] = serious(await new AxeBuilder({ page }).analyze());
    layout[name] = await page.evaluate(() => {
      const ps = [...document.querySelectorAll('[data-markdown] p')] as HTMLElement[];
      const cs = ps[0] ? getComputedStyle(ps[0]) : null;
      // Characters per line, an estimate: text length over line count for paragraphs of 3 or more lines.
      const perLine = ps
        .map((p) => {
          const lh = parseFloat(getComputedStyle(p).lineHeight);
          const lines = Math.round(p.getBoundingClientRect().height / lh);
          return lines >= 3 ? (p.textContent ?? '').length / lines : null;
        })
        .filter((x): x is number => x !== null)
        .sort((a, b) => a - b);
      const h1 = document.querySelector('#content h1');
      // Design pass (FR-UI-10, 2026-11-23): page title family, lesson language, table breaking, toolbar buttons, the
      // lab block's width against the reading column, the header's height.
      const td = document.querySelector('[data-markdown] td');
      const tdCs = td ? getComputedStyle(td) : null;
      const tb = document.querySelector('.lesson-toolbar .acme-button');
      const tbCs = tb ? getComputedStyle(tb) : null;
      const labBlock = document.querySelector('.cell[data-kind="lab"] .lab') as HTMLElement | null;
      const header = document.querySelector('header.app-header') as HTMLElement | null;
      return {
        // clientWidth excludes a vertical scrollbar, which innerWidth includes.
        overflow_px: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        widest_p_px: Math.max(0, ...ps.map((p) => Math.round(p.getBoundingClientRect().width))),
        p_font_size: cs?.fontSize ?? '',
        p_line_height: cs?.lineHeight ?? '',
        p_font_family: cs?.fontFamily ?? '',
        h1_px: h1 ? getComputedStyle(h1).fontSize : '',
        h1_family: h1 ? getComputedStyle(h1).fontFamily : '',
        chars_per_line_median: perLine.length ? Math.round(perLine[Math.floor(perLine.length / 2)]!) : null,
        // WEB-UI FR-UI-32: the lesson's language sits on its content nodes (the title, the markdown blocks, the
        // output areas), never on div.lesson, which also holds chrome.
        title_lang: document.querySelector('#content div.lesson h1')?.getAttribute('lang') ?? null,
        markdown_lang: document.querySelector('#content [data-markdown]')?.getAttribute('lang') ?? null,
        output_lang: document.querySelector('#content .outputs')?.getAttribute('lang') ?? null,
        output_present: document.querySelector('#content .outputs') !== null,
        td_hyphens: tdCs?.hyphens ?? null,
        td_overflow_wrap: tdCs?.overflowWrap ?? null,
        toolbar_button_radius: tbCs?.borderTopLeftRadius ?? null,
        toolbar_button_height: tb ? Math.round(tb.getBoundingClientRect().height) : null,
        lab_px: labBlock ? Math.round(labBlock.getBoundingClientRect().width) : null,
        header_px: header ? Math.round(header.getBoundingClientRect().height) : null,
      };
    });
  };
  const el = async (name: string, selector: string) => {
    const loc = page.locator(selector).first();
    if ((await loc.count()) === 0) return;
    await loc.scrollIntoViewIfNeeded();
    await loc.screenshot({ path: resolve(dir, `${name}.png`) });
  };
  const nav = () => page.getByRole('navigation', { name: 'Lesson contents' });
  const toggle = () => page.getByRole('button', { name: 'Contents' });
  for (const w of WIDTHS) {
    // Sign-in page in a fresh context (no session).
    const anon = await browser.newContext({ viewport: { width: w, height: 900 }, locale: 'en-US' });
    const p = await anon.newPage();
    await p.goto('/api/auth/signin');
    await p.screenshot({ path: resolve(dir, `${w}-signin.png`), fullPage: true });
    signinAxe[`${w}-signin`] = serious(await new AxeBuilder({ page: p }).analyze());
    await anon.close();

    await page.setViewportSize({ width: w, height: 900 });
    await page.goto('/lessons');
    await expect(page.getByRole('heading', { name: 'Lessons' })).toBeVisible({ timeout: 30_000 });
    await page.screenshot({ path: resolve(dir, `${w}-list.png`), fullPage: true });
    await check(`${w}-list`);
    if (w === WIDTHS[0]) {
      // FR-UI-16 (code review B1): the production image serves /theme.js, and a stored Dark applies on reload.
      const theme = await page.request.get('/theme.js');
      expect.soft(theme.status(), 'GET /theme.js').toBe(200);
      expect.soft(theme.headers()['content-type'] ?? '', '/theme.js content type').toMatch(/javascript/);
      await page.evaluate(() => localStorage.setItem('reader-ai.theme', 'dark'));
      await page.reload();
      await expect.soft(page.locator('html'), 'stored dark applies on reload').toHaveAttribute('data-theme', 'dark');
      await page.evaluate(() => localStorage.removeItem('reader-ai.theme'));
      await page.reload();
      await expect(page.getByRole('heading', { name: 'Lessons' })).toBeVisible({ timeout: 30_000 });
    }
    // Design pass, FR-UI-6: every published lesson is a visible link on `/` before any click; a group of more than 12
    // lessons starts collapsed with exactly its published rows.
    for (const l of listed.filter((x) => x.latest_sha256))
      await expect.soft(page.locator(`#content a[href="/lessons/${l.lesson_id}"]`).first(), `published ${l.lesson_id} linked (${w})`).toBeVisible();
    const byCourse = new Map<string, Listed[]>();
    for (const x of listed) byCourse.set(x.course_id, [...(byCourse.get(x.course_id) ?? []), x]);
    for (const [courseId, ls] of byCourse) {
      if (ls.length <= 12) continue;
      const group = page.locator(`#content #course-${courseId}`);
      await expect.soft(group.getByRole('button', { expanded: false }).first(), `course ${courseId} collapsed (${w})`).toBeVisible();
      await expect.soft(group.getByRole('listitem'), `course ${courseId} shows its published rows (${w})`).toHaveCount(ls.filter((x) => x.latest_sha256).length);
    }
    // FR-UI-17: the sidebar beside the page at 1280, behind the header's Courses button below 75rem.
    const sidebar = page.getByRole('navigation', { name: 'Courses' });
    if (w === 1280) {
      await expect.soft(sidebar.first(), 'sidebar visible (1280)').toBeVisible();
    } else {
      await expect.soft(sidebar.first(), `sidebar hidden (${w})`).toBeHidden();
      await page.getByRole('button', { name: 'Courses' }).click();
      await expect.soft(page.getByRole('dialog').getByRole('navigation', { name: 'Courses' }), `drawer opens (${w})`).toBeVisible();
      await page.screenshot({ path: resolve(dir, `${w}-list-sidebar-drawer.png`) });
      await page.keyboard.press('Escape');
    }
    // FR-UI-11: the skip link is the first Tab stop and moves focus to main#content.
    await page.locator('body').focus();
    // Below 75rem the drawer's Escape returned focus to the Courses button, and Chromium keeps that button as the
    // sequential-focus starting point even after body.focus() or blur(); reload so the first Tab starts at the
    // document (live run 2026-11-24).
    if (w !== 1280) {
      await page.reload();
      await expect(page.getByRole('heading', { name: 'Lessons' })).toBeVisible({ timeout: 30_000 });
    }
    await page.keyboard.press('Tab');
    await expect.soft(page.getByRole('link', { name: 'Skip to content' })).toBeFocused();
    await page.screenshot({ path: resolve(dir, `${w}-skip-link.png`) });
    await page.keyboard.press('Enter');
    await expect.soft(page.locator('main#content')).toBeFocused();

    await page.goto(`/lessons/${lessonId}`);
    await expect(page.locator('.cell').first()).toBeVisible({ timeout: 30_000 });
    await page.screenshot({ path: resolve(dir, `${w}-lesson-top.png`) });
    if (w !== 390) await page.screenshot({ path: resolve(dir, `${w}-lesson-full.png`), fullPage: true });
    await el(`${w}-lesson-references`, '.cell:has(.references)');
    await el(`${w}-lesson-lab`, '.cell:has(.lab)');
    await el(`${w}-lesson-open`, '.cell[data-kind="open"]');
    await el(`${w}-lesson-recall`, '.recall-deck');
    await check(`${w}-lesson`);
    // Design pass: breadcrumbs (FR-NOTEBOOK-11), the sidebar's current lesson at 1280 (FR-UI-17), the tutor panel
    // opened from the toolbar (SRV-TUTOR FR-TUTOR-11).
    await expect.soft(page.getByRole('navigation', { name: 'Breadcrumb' }).locator('[aria-current="page"]'), `breadcrumb current (${w})`).toHaveText(l02Title);
    if (w === 1280)
      await expect.soft(page.getByRole('navigation', { name: 'Courses' }).first().locator(`a[href="/lessons/${lessonId}"]`), 'sidebar marks L02').toHaveAttribute('aria-current', 'page');
    await page.locator('.lesson-toolbar').getByRole('button', { name: 'Ask the tutor' }).click();
    await el(`${w}-lesson-tutor`, '#tutor');
    axe[`${w}-lesson-tutor-open`] = serious(await new AxeBuilder({ page }).include('#tutor').analyze());
    await page.getByRole('button', { name: 'Close the tutor' }).click();
    // WEB-NOTEBOOK FR-NOTEBOOK-11: the contents column at 1280 and 1024, behind the toggle at 390.
    await page.evaluate(() => window.scrollTo(0, 0));
    const firstEntry = nav().getByRole('link').first();
    if (w === 390) {
      await expect.soft(firstEntry, 'contents hidden before the toggle (390)').toBeHidden();
      await toggle().click();
      await expect.soft(firstEntry, 'contents visible after the toggle (390)').toBeVisible();
      await page.screenshot({ path: resolve(dir, `${w}-lesson-contents-open.png`) });
    } else {
      await expect.soft(toggle(), `no Contents button (${w})`).toBeHidden();
      await expect.soft(firstEntry, `contents visible (${w})`).toBeVisible();
    }
    // Following the last entry (its target far down the page, not in view before) scrolls to it and focuses it.
    // Since the design pass the contents end with "Ask the tutor" (#tutor, FR-NOTEBOOK-11), which opens the panel
    // rather than scrolling to a section; take the last section entry.
    const lastEntry = nav().locator('a:not([href="#tutor"])').last();
    const href = (await lastEntry.getAttribute('href')) ?? '';
    await expect.soft(page.locator(href), `${href} not in view before the click (${w})`).not.toBeInViewport();
    await lastEntry.click();
    await expect.soft(page.locator(href), `${href} focused (${w})`).toBeFocused();
    await expect.soft(page.locator(href), `${href} in view (${w})`).toBeInViewport();
    if (w === 390) await expect.soft(firstEntry, 'contents close after an entry (390)').toBeHidden();
    // FR-NOTEBOOK-11 (design pass): after the scroll exactly one entry is the current section. At 390 px following an
    // entry closed the contents, and a hidden nav has no role, so getByRole found no nav and counted 0 (live run
    // 2026-11-24); read the marker with the contents reopened.
    if (w === 390) await toggle().click();
    await expect.soft(nav().locator('a[aria-current="location"]'), `one current section (${w})`).toHaveCount(1);
    if (w === 390) await toggle().click();
    // Keyboard: the first Tab stops from the top of the lesson, screenshot of the focused control.
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.locator('body').focus();
    for (let i = 0; i < 4; i += 1) await page.keyboard.press('Tab');
    await page.screenshot({ path: resolve(dir, `${w}-lesson-focus.png`) });

    await page.goto('/no-such-page');
    await page.screenshot({ path: resolve(dir, `${w}-notfound.png`), fullPage: true });
    await check(`${w}-notfound`);
    // Design pass (FR-UI-10): no overflow on an unpublished lesson and on /import either (GETs only; no plan is
    // previewed or confirmed here).
    if (unpublished) {
      await page.goto(`/lessons/${unpublished.lesson_id}`);
      await expect(page.locator('#content h1')).toBeVisible({ timeout: 30_000 });
      await page.screenshot({ path: resolve(dir, `${w}-unpublished.png`), fullPage: true });
      await check(`${w}-unpublished`);
    }
    await page.goto('/import');
    await expect(page.getByRole('heading', { name: 'Import a source' })).toBeVisible({ timeout: 30_000 });
    await page.screenshot({ path: resolve(dir, `${w}-import.png`), fullPage: true });
    await check(`${w}-import`);
  }
  // Design pass (FR-UI-10, FR-UI-16): the list and L02 in the dark scheme at 1280 px, axe and overflow.
  const dark = await browser.newContext({ storageState: await context.storageState(), viewport: { width: 1280, height: 900 }, colorScheme: 'dark', locale: 'en-US' });
  const dp = await dark.newPage();
  for (const [name, path] of [['dark-1280-list', '/'], ['dark-1280-lesson', `/lessons/${lessonId}`]] as const) {
    await dp.goto(path);
    await expect(dp.locator('#content h1').first()).toBeVisible({ timeout: 30_000 });
    await dp.screenshot({ path: resolve(dir, `${name}.png`) });
    axe[name] = serious(await new AxeBuilder({ page: dp }).analyze());
    const overflow = await dp.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect.soft(overflow, `no horizontal scroll ${name}`).toBeLessThanOrEqual(0);
  }
  await dark.close();
  results.ui = { widths: [...WIDTHS], axe_serious_critical: axe, signin_axe_serious_critical_report_only: signinAxe, layout, revision: sha };
  for (const [name, issues] of Object.entries(axe)) expect.soft(issues, `axe ${name}`).toEqual([]);
  for (const [name, l] of Object.entries(layout)) {
    expect.soft(l.overflow_px, `no horizontal scroll ${name}`).toBeLessThanOrEqual(0);
    const w = Number(name.split('-')[0]);
    // Design pass (FR-UI-11): the header is present and one row (its declared 3.5rem min-height) at every width.
    expect.soft(l.header_px, `header present ${name}`).not.toBeNull();
    expect.soft(l.header_px ?? Infinity, `header one row ${name}`).toBeLessThanOrEqual(56);
    if (name.endsWith('-list')) {
      // FR-UI-10 (design pass): the app page title in the sans.
      expect.soft(l.h1_px, `page title size ${name}`).toBe(w === 390 ? '24px' : '28px');
      expect.soft(l.h1_family.startsWith('ui-serif'), `page title family ${name}`).toBe(false);
    }
    if (!name.endsWith('-lesson')) continue;
    expect.soft(l.widest_p_px, `reading column > 0 ${name}`).toBeGreaterThan(0);
    expect.soft(l.widest_p_px, `reading column ≤ 608 ${name}`).toBeLessThanOrEqual(608);
    expect.soft(l.p_font_size, `prose size ${name}`).toBe('17px');
    expect.soft(Math.abs(parseFloat(l.p_line_height) - 28.05), `prose line height ${name}`).toBeLessThanOrEqual(0.1);
    expect.soft(l.p_font_family.startsWith('ui-serif'), `prose family ${name}`).toBe(true);
    // Design pass (FR-UI-10): heading scale, language, table breaking, toolbar buttons, the wide lab block. Each hook
    // must be present before its value is checked (review).
    for (const [hook, value] of [
      ['#content div.lesson h1[lang]', l.title_lang], ['#content [data-markdown][lang]', l.markdown_lang],
      ['[data-markdown] td', l.td_hyphens],
      ['.lesson-toolbar .acme-button', l.toolbar_button_height], ['.cell[data-kind="lab"] .lab', l.lab_px],
    ] as const)
      expect.soft(value, `${hook} present ${name}`).not.toBeNull();
    expect.soft(l.h1_px, `h1 size ${name}`).toBe(w === 390 ? '28px' : '32px');
    // WEB-UI FR-UI-32: the content nodes carry the lesson's language (L02 is Russian).
    expect.soft(l.title_lang, `lesson title lang ${name}`).toBe('ru');
    expect.soft(l.markdown_lang, `lesson markdown lang ${name}`).toBe('ru');
    if (l.output_present) expect.soft(l.output_lang, `lesson output lang ${name}`).toBe('ru');
    expect.soft(l.td_hyphens, `td hyphens ${name}`).toBe('auto');
    expect.soft(l.td_overflow_wrap, `td overflow-wrap ${name}`).toBe('break-word');
    expect.soft(l.toolbar_button_radius, `toolbar button radius ${name}`).toBe('6px');
    expect.soft(l.toolbar_button_height, `toolbar button height ${name}`).toBe(28);
    if (w === 390) expect.soft(l.lab_px ?? 0, `lab within the column ${name}`).toBeLessThanOrEqual(l.widest_p_px + 1);
    else {
      expect.soft(l.lab_px ?? 0, `lab wider than prose ${name}`).toBeGreaterThanOrEqual(l.widest_p_px + 64);
      expect.soft(l.lab_px ?? 0, `lab at most 800 ${name}`).toBeLessThanOrEqual(800);
    }
  }
});

// SRV-AUTH FR-AUTH-21 [live]: the restyled pages on the running stack, and the passkey flow proven unchanged.
test('auth: the sign-in and bootstrap pages, then a real sign-out and sign-in', async ({ browser }) => {
  only('auth');
  test.setTimeout(5 * 60_000);
  const dir = resolve(OUT, 'auth');
  mkdirSync(dir, { recursive: true });
  const axe: Record<string, string[]> = {};
  const overflow: Record<string, number> = {};
  for (const w of WIDTHS) {
    // A fresh context per page: no session, so the pages render as a visitor sees them. The bootstrap page is
    // opened without a token (the no-token state), so no bootstrap request is made.
    for (const name of ['signin', 'bootstrap'] as const) {
      const anon = await browser.newContext({ viewport: { width: w, height: 900 }, locale: 'en-US' });
      const p = await anon.newPage();
      await p.goto(`/api/auth/${name}`);
      await expect(p.locator('main.auth')).toHaveAttribute('data-state', name === 'signin' ? 'ready' : 'no_token');
      await p.screenshot({ path: resolve(dir, `${w}-${name}.png`) });
      const r = await new AxeBuilder({ page: p }).analyze();
      axe[`${w}-${name}`] = r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id);
      overflow[`${w}-${name}`] = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      if (name === 'signin') {
        await p.keyboard.press('Tab');
        await expect.soft(p.locator('#go'), `button focused (${w})`).toBeFocused();
        const outline = await p.locator('#go').evaluate((b) => `${getComputedStyle(b).outlineWidth} ${getComputedStyle(b).outlineStyle}`);
        expect.soft(outline, `focus outline (${w})`).toBe('2px solid');
        await p.screenshot({ path: resolve(dir, `${w}-signin-focus.png`) });
      }
      await anon.close();
    }
  }
  // slice.live.ts's sequence ("sign out, then sign in through the real page with the same passkey"), for the owner.
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto('/');
  // Design pass (WEB-UI FR-UI-5, FR-UI-11): Sign out is an item of the user menu.
  await page.getByRole('button', { name: /^Account menu for / }).click();
  await page.getByRole('menuitem', { name: 'Sign out' }).click();
  await page.waitForURL(/\/api\/auth\/signin$/);
  expect((await api.get('/api/me')).status(), 'signed out').toBe(401);
  await page.screenshot({ path: resolve(dir, 'signed-out.png') });
  await page.getByRole('button', { name: 'Sign in with a passkey' }).click();
  await page.waitForURL((u) => u.pathname === '/', { timeout: 30_000 });
  const me = await api.get('/api/me');
  expect(me.status(), 'signed in again through the page').toBe(200);
  expect(((await me.json()) as { role: string }).role).toBe('owner');
  results.auth = { widths: [...WIDTHS], axe_serious_critical: axe, overflow_px: overflow, signin_again: me.status() };
  for (const [k, v] of Object.entries(axe)) expect.soft(v, `axe ${k}`).toEqual([]);
  for (const [k, v] of Object.entries(overflow)) expect.soft(v, `overflow ${k}`).toBeLessThanOrEqual(0);
});

// SRV-AUTH FR-AUTH-32 [live]: open sign-up with owner approval (ADR-0031). Each test is its own PASS/FAIL line; a
// SKIP is never evidence (OPS-DOD FR-DOD-5). The run touches only the accounts it creates: their handles and ids are
// written to signup-created.json as soon as they are known, and web_live.py deletes exactly those by id.
const SIGNUP_EXPECTED = process.env.READER_SIGNUP_EXPECTED ?? '';
const signupState: { skip: string | null; visitor?: BrowserContext; vpage?: Page; handles: string[]; ids: Record<string, string> } = {
  skip: null,
  handles: [],
  ids: {},
};
const runHandle = () => `lc-${[...crypto.getRandomValues(new Uint8Array(4))].map((b) => b.toString(16).padStart(2, '0')).join('')}`;
const writeCreated = () =>
  writeFileSync(resolve(OUT, 'signup-created.json'), `${JSON.stringify({ handles: signupState.handles, ids: Object.values(signupState.ids) })}\n`);
const onlyOpen = () => {
  only('signup');
  test.skip(SIGNUP_EXPECTED !== 'open', 'signup off in reader.yaml');
  test.skip(Boolean(signupState.skip), signupState.skip ?? '');
};
const withPasskey = async (ctx: BrowserContext, p: Page) => {
  const session = await ctx.newCDPSession(p);
  await session.send('WebAuthn.enable', { enableUI: false });
  await session.send('WebAuthn.addVirtualAuthenticator', {
    options: {
      protocol: 'ctap2', ctap2Version: 'ctap2_1', transport: 'internal', hasResidentKey: true,
      hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true,
    },
  });
};
/** Sign up `handle` through the page in `p`; returns the options response's status and error code. */
const signUpThroughPage = async (p: Page, handle: string): Promise<{ status: number; code: string }> => {
  signupState.handles.push(handle);
  writeCreated();
  await p.goto('/api/auth/signup');
  await p.locator('#handle').fill(handle);
  await p.locator('#display-name').fill('Live Check');
  const options = p.waitForResponse((r) => r.url().endsWith('/api/auth/signup/options'));
  await p.getByRole('button', { name: 'Create account with a passkey' }).click();
  const res = await options;
  const body = (await res.json().catch(() => ({}))) as { error?: string };
  return { status: res.status(), code: body.error ?? '' };
};
const pendingList = async () => (await (await api.get('/api/auth/signups')).json()) as { pending: { id: string; handle: string }[] };
const ownerSignsInAgain = async () => {
  // Session mode has no virtual passkey to sign in again with, and its row is already recent.
  if (SESSION) return;
  await page.goto('/');
  await page.getByRole('button', { name: 'Sign out' }).click();
  await page.waitForURL(/\/api\/auth\/signin$/);
  await page.getByRole('button', { name: 'Sign in with a passkey' }).click();
  await page.waitForURL((u) => u.pathname === '/', { timeout: 30_000 });
};

test('signup: the stack serves the sign-up mode reader.yaml asks for', async () => {
  only('signup');
  expect(['open', 'off'], 'web_live.py derived the expected mode').toContain(SIGNUP_EXPECTED);
  const status = (await api.get('/api/auth/signup')).status();
  expect(status).toBe(SIGNUP_EXPECTED === 'open' ? 200 : 404);
});

test('signup off: GET /api/auth/signup and both POSTs are 404', async () => {
  only('signup');
  test.skip(SIGNUP_EXPECTED !== 'off', 'signup open in reader.yaml');
  expect((await api.get('/api/auth/signup')).status()).toBe(404);
  for (const path of ['/api/auth/signup/options', '/api/auth/signup/verify'])
    expect((await post(path, { handle: 'lc-00000000', display_name: 'x' })).status(), path).toBe(404);
});

test('signup: a visitor signs up through the page and waits for approval', async ({ browser }) => {
  onlyOpen();
  test.setTimeout(3 * 60_000);
  if ((await pendingList()).pending.length >= 20) {
    signupState.skip = 'pending cap full';
    test.skip(true, signupState.skip);
  }
  signupState.visitor = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: 'en-US' });
  signupState.vpage = await signupState.visitor.newPage();
  await withPasskey(signupState.visitor, signupState.vpage);
  const handle = runHandle();
  const first = await signUpThroughPage(signupState.vpage, handle);
  if (first.status === 429 && first.code === 'rate_limited') {
    signupState.skip = 'global sign-up limit used';
    test.skip(true, signupState.skip);
  }
  expect(first.status, 'options').toBe(200);
  await expect(signupState.vpage.locator('main.auth')).toHaveAttribute('data-state', 'pending', { timeout: 30_000 });
  const row = (await pendingList()).pending.find((r) => r.handle === handle);
  expect(row, 'the request is listed for the owner').toBeTruthy();
  signupState.ids[handle] = row!.id;
  writeCreated();
});

test('signup: the pending visitor sees pending_approval at sign-in and /api/me is 401', async () => {
  onlyOpen();
  const vp = signupState.vpage!;
  await vp.goto('/api/auth/signin');
  await vp.getByRole('button', { name: 'Sign in with a passkey' }).click();
  await expect(vp.locator('main.auth')).toHaveAttribute('data-state', 'pending_approval', { timeout: 30_000 });
  expect((await vp.request.get('/api/me')).status()).toBe(401);
});

test('signup: the owner approves the request on the Sign-ups screen', async () => {
  onlyOpen();
  const handle = signupState.handles[0]!;
  await ownerSignsInAgain();
  await page.goto('/signups');
  await page.getByRole('button', { name: `Approve @${handle}` }).click();
  await expect(page.getByText(`@${handle} approved.`)).toBeVisible();
});

test('signup: the approved account signs in as a learner', async () => {
  onlyOpen();
  const vp = signupState.vpage!;
  await vp.goto('/api/auth/signin');
  await vp.getByRole('button', { name: 'Sign in with a passkey' }).click();
  await vp.waitForURL((u) => u.pathname === '/', { timeout: 30_000 });
  const me = await vp.request.get('/api/me');
  expect(me.status()).toBe(200);
  const body = (await me.json()) as { handle: string; role: string };
  expect([body.handle, body.role]).toEqual([signupState.handles[0], 'learner']);
});

test('signup: a second request is rejected on the screen and is gone', async ({ browser }) => {
  onlyOpen();
  test.setTimeout(3 * 60_000);
  const other = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: 'en-US' });
  try {
    const op = await other.newPage();
    await withPasskey(other, op);
    const handle = runHandle();
    expect((await signUpThroughPage(op, handle)).status, 'options').toBe(200);
    await expect(op.locator('main.auth')).toHaveAttribute('data-state', 'pending', { timeout: 30_000 });
    const row = (await pendingList()).pending.find((r) => r.handle === handle);
    expect(row).toBeTruthy();
    signupState.ids[handle] = row!.id;
    writeCreated();
    await page.goto('/signups');
    await page.getByRole('button', { name: `Reject @${handle}` }).click();
    await page.getByRole('button', { name: 'Reject', exact: true }).click();
    await expect(page.getByText(`@${handle} rejected.`)).toBeVisible();
    expect((await pendingList()).pending.some((r) => r.handle === handle)).toBe(false);
  } finally {
    await other.close();
    await signupState.visitor?.close();
  }
});

// WEB-MANAGE [live]: the manage page's course flows on a scratch course this run creates, and the learner's refusals
// (INV-MANAGE-2). The run touches only that course: its plan id is on disk before the import, and web_live.py deletes
// the course's rows by that plan id afterwards. No compile, no tutor question: $0.
const LEARNER_SESSION = process.env.READER_LEARNER_SESSION ?? '';
const scratch = { planId: '', courseId: '', lessonId: '', title: '' };
const writeScratch = () =>
  writeFileSync(resolve(OUT, 'manage-created.json'), `${JSON.stringify({ plan_course_ids: scratch.planId ? [scratch.planId] : [], course_ids: scratch.courseId ? [scratch.courseId] : [] })}\n`);
const onlyScratch = () => {
  only('manage');
  test.skip(!scratch.courseId, 'the scratch course was not created (see the first manage test)');
};
const del = (path: string, data: unknown) => api.delete(path, { data, headers: { Origin: new URL(test.info().project.use.baseURL!).origin } });
type CourseRow = { course_id: string; title: string; version: number };
const coursesIn = async (state: 'active' | 'archived' | 'deleted') => {
  const res = await api.get(`/api/courses?state=${state}`);
  expect(res.status(), `GET /api/courses?state=${state}`).toBe(200);
  return ((await res.json()) as { courses: CourseRow[] }).courses;
};
const stateOf = async (courseId: string) => {
  for (const s of ['active', 'archived', 'deleted'] as const) if ((await coursesIn(s)).some((c) => c.course_id === courseId)) return s;
  return 'missing';
};
// e2e/web/manage/manage.spec.ts's helper: the previous menu is gone before the next opens.
const courseMenu = async (title: string) => {
  await expect(page.getByRole('menu')).toHaveCount(0);
  const trigger = page.getByRole('button', { name: `Actions for ${title}`, exact: true });
  await expect(trigger).not.toHaveAttribute('aria-expanded', 'true');
  await trigger.click();
  await expect(trigger).toHaveAttribute('aria-expanded', 'true');
  return page.getByRole('menu');
};
/** An active or archived scratch course is deleted (soft), so the owner's list positions close up before web_live.py
 * removes the rows. Idempotent; the last manage test and afterAll (which runs after a serial failure) both call it. */
const softDeleteScratch = async () => {
  if (!scratch.courseId) return;
  const current = [...(await coursesIn('active')), ...(await coursesIn('archived'))].find((x) => x.course_id === scratch.courseId);
  if (!current) return;
  const res = await del(`/api/courses/${scratch.courseId}`, { confirm: [...current.title.normalize('NFC')].slice(0, 40).join('').trim() });
  expect(res.status(), 'DELETE the scratch course').toBe(200);
};
const manageDir = () => {
  const dir = resolve(OUT, 'manage');
  mkdirSync(dir, { recursive: true });
  return dir;
};

test('manage: a scratch course is imported onto the pilot material (no compile)', async () => {
  only('manage');
  scratch.planId = `lc-manage-${[...crypto.getRandomValues(new Uint8Array(4))].map((b) => b.toString(16).padStart(2, '0')).join('')}`;
  scratch.title = scratch.planId;
  writeScratch(); // before the import, so a run that dies after it still names the course for the cleanup
  const res = await post('/api/pipeline/courses', {
    course: { id: scratch.planId, title: scratch.title, material_sha256: plan().material.sha256 },
    lessons: [{ id: 'M01', title: 'Live check lesson', pages: { pdf: [1, 1] } }],
  });
  expect(res.status(), 'scratch course import (409 no_material: import the pilot first, step `import`)').toBe(200);
  const body = (await res.json()) as { course_id: string; lessons: { lesson_id: string }[] };
  scratch.courseId = body.course_id;
  scratch.lessonId = body.lessons[0]!.lesson_id;
  writeScratch();
  expect(await stateOf(scratch.courseId)).toBe('active');
  results.manage = { course_id: scratch.courseId, lesson_id: scratch.lessonId };
});

test('manage: the learner gets 404 on the scratch course and 403 on owner-only collections', async ({ browser }) => {
  onlyScratch();
  expect(LEARNER_SESSION.length, 'web_live.py hands a learner session (live-check in reader.yaml)').toBeGreaterThan(20);
  const baseURL = test.info().project.use.baseURL!;
  const origin = new URL(baseURL).origin;
  const learner = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: 'en-US' });
  try {
    await learner.addCookies([{ name: '__Host-reader_session', value: LEARNER_SESSION, url: baseURL, secure: true, httpOnly: true, sameSite: 'Lax' }]);
    const lp = await learner.newPage();
    const me = await lp.request.get('/api/me');
    expect(me.status(), 'the learner session signs in').toBe(200);
    expect(((await me.json()) as { role: string }).role).toBe('learner');
    const { courseId: c, lessonId: l } = scratch;
    // [method, path, body, status, error code]; every write is refused before it touches a row (INV-LESSON-20,
    // SRV-AUTH INV-AUTH-20, SRV-INGEST FR-INGEST-32). The material id is a run-made one that does not exist.
    const calls: [string, string, unknown, number, string][] = [
      ['GET', `/api/courses/${c}/impact`, undefined, 404, 'not_found'],
      ['GET', `/api/courses/${c}/lessons?state=deleted`, undefined, 404, 'not_found'],
      ['POST', `/api/courses/${c}`, { version: 1, title: 'lc-learner' }, 404, 'not_found'],
      ['POST', `/api/courses/${c}/archive`, {}, 404, 'not_found'],
      ['POST', `/api/courses/${c}/unarchive`, { at: 'first' }, 404, 'not_found'],
      ['DELETE', `/api/courses/${c}`, { confirm: scratch.title }, 404, 'not_found'],
      ['POST', `/api/courses/${c}/restore`, { at: 'first' }, 404, 'not_found'],
      ['GET', `/api/lessons/${l}`, undefined, 404, 'not_found'],
      ['POST', `/api/lessons/${l}`, { version: 1, title: 'lc-learner' }, 404, 'not_found'],
      ['POST', `/api/lessons/${l}/skip`, {}, 404, 'not_found'],
      ['DELETE', `/api/lessons/${l}`, {}, 404, 'not_found'],
      ['GET', '/api/auth/users', undefined, 403, 'owner_only'],
      ['GET', '/api/settings', undefined, 403, 'owner_only'],
      ['GET', '/api/audit', undefined, 403, 'owner_only'],
      ['DELETE', `/api/materials/${scratch.planId}`, { confirm: 'x' }, 403, 'owner_only'],
    ];
    const got: { method: string; path: string; status: number; error: string }[] = [];
    for (const [method, path, data, status, code] of calls) {
      const opts = data === undefined ? {} : { data, headers: { Origin: origin } };
      const res = await lp.request.fetch(path, { method, ...opts });
      const error = ((await res.json().catch(() => ({}))) as { error?: string }).error ?? '';
      got.push({ method, path: path.replace(c, '{course}').replace(l, '{lesson}').replace(scratch.planId, '{material}'), status: res.status(), error });
      expect.soft([res.status(), error], `learner ${method} ${path}`).toEqual([status, code]);
    }
    const listed = ((await (await lp.request.get('/api/lessons')).json()) as { lessons: { course_id: string; lesson_id: string; title: string }[] }).lessons;
    expect.soft(listed.some((x) => x.course_id === c), 'the learner lists no lesson of the scratch course').toBe(false);
    // No owner control on the learner's pages (INV-MANAGE-2 [browser] on the real stack). The list must have settled
    // (lessons loaded, the lazy manage slot rendered) before an absence proves anything (deep-reviewer, 2026-12-04).
    const lessonsLoaded = lp.waitForResponse((r) => new URL(r.url()).pathname === '/api/lessons' && r.request().method() === 'GET');
    await lp.goto('/lessons');
    await lessonsLoaded;
    await expect(lp.getByRole('heading', { level: 1, name: 'Lessons', exact: true })).toBeVisible({ timeout: 30_000 });
    if (listed.length > 0) await expect(lp.locator('#content .course-group').first()).toBeVisible({ timeout: 30_000 });
    const row = lp.locator('#content .course-group li').filter({ has: lp.locator('a[href^="/lessons/"]') }).first();
    if (listed.length > 0 && (await row.count()) > 0) {
      // A learner's lesson row keeps the two reader items (FR-MANAGE-4: Mark as done, Clear tutor history); opening
      // the menu sends no request (INV-MANAGE-1).
      await row.hover();
      const trigger = row.getByRole('button', { name: /^Actions for / });
      await expect(trigger, 'the lesson menu renders for the learner').toBeVisible({ timeout: 30_000 });
      await trigger.click();
      await expect.soft(lp.getByRole('menu').getByRole('menuitem'), 'reader items only').toHaveText([/^Mark as (not )?done$/, 'Clear tutor history…']);
      await lp.keyboard.press('Escape');
    } else if (listed.length === 0) {
      await expect(lp.getByText('No lessons yet')).toBeVisible({ timeout: 30_000 });
    }
    await expect.soft(lp.locator(`#course-${c}`), 'the scratch course is not on the learner list').toHaveCount(0);
    await expect.soft(lp.locator('.course-head').getByRole('button', { name: /^Actions for / }), 'no course menu for the learner').toHaveCount(0);
    await expect.soft(lp.getByRole('button', { name: /^Archived \(/ })).toHaveCount(0);
    await lp.goto('/settings');
    await expect.soft(lp.getByRole('tab')).toHaveText(['Appearance', 'Account']);
    await lp.screenshot({ path: resolve(manageDir(), 'learner-settings.png'), fullPage: true });
    results.manage = { ...(results.manage as object), learner: got };
  } finally {
    await learner.close();
  }
  // The owner's course is unchanged by the learner's attempts.
  const row = (await coursesIn('active')).find((x) => x.course_id === scratch.courseId);
  expect([row?.title, row?.version], 'scratch course unchanged').toEqual([scratch.title, 1]);
});

test('manage: the owner renames the scratch course on the list', async () => {
  onlyScratch();
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto('/lessons');
  const group = page.locator(`#course-${scratch.courseId}`);
  await expect(group.getByRole('heading', { level: 2 })).toHaveText(scratch.title, { timeout: 30_000 });
  await (await courseMenu(scratch.title)).getByRole('menuitem', { name: 'Rename' }).click();
  const box = page.getByRole('textbox', { name: 'Course title' });
  const renamed = `${scratch.planId} renamed`;
  await box.fill(renamed);
  await box.press('Enter');
  await expect(group.getByRole('heading', { level: 2 })).toHaveText(renamed);
  scratch.title = renamed;
  const row = (await coursesIn('active')).find((x) => x.course_id === scratch.courseId);
  expect([row?.title, row?.version], 'renamed on the server, version 2').toEqual([renamed, 2]);
  await page.screenshot({ path: resolve(manageDir(), 'renamed.png') });
});

test('manage: archive with Undo, then archive and unarchive from the Archived list', async () => {
  onlyScratch();
  const group = page.locator(`#course-${scratch.courseId}`);
  await (await courseMenu(scratch.title)).getByRole('menuitem', { name: 'Archive' }).click();
  await expect(page.getByText('Course archived.')).toBeVisible();
  await expect(group).toHaveCount(0);
  expect(await stateOf(scratch.courseId), 'archived on the server').toBe('archived');
  await page.getByRole('button', { name: 'Undo' }).click();
  await expect(page.getByText('Course restored.')).toBeVisible();
  await expect(group).toHaveCount(1);
  expect(await stateOf(scratch.courseId), 'Undo unarchived it').toBe('active');

  await (await courseMenu(scratch.title)).getByRole('menuitem', { name: 'Archive' }).click();
  await expect(group).toHaveCount(0);
  const archived = page.getByRole('region', { name: /^Archived \(\d+\)$/ });
  await archived.getByRole('button', { name: /^Archived \(\d+\)$/ }).click();
  const row = archived.getByRole('listitem').filter({ hasText: scratch.title });
  await expect(row).toBeVisible();
  await page.screenshot({ path: resolve(manageDir(), 'archived-list.png'), fullPage: true });
  await row.getByRole('button', { name: 'Unarchive' }).click();
  await expect(group).toHaveCount(1);
  expect(await stateOf(scratch.courseId), 'unarchived from the Archived list').toBe('active');
  // FR-MANAGE-3: a course unarchived from the list returns at the top.
  expect((await coursesIn('active'))[0]?.course_id, 'unarchived at the top').toBe(scratch.courseId);
});

test('manage: delete with typed confirmation, then restore on Settings → Data', async () => {
  onlyScratch();
  const group = page.locator(`#course-${scratch.courseId}`);
  await expect(page.getByRole('menu')).toHaveCount(0);
  await (await courseMenu(scratch.title)).getByRole('menuitem', { name: 'Delete…' }).click();
  const dialog = page.getByRole('dialog', { name: `Delete the course “${scratch.title}”?` });
  await expect(dialog).toBeVisible();
  const confirm = dialog.getByRole('button', { name: 'Delete' });
  await expect(confirm, 'disabled before the title is typed').toBeDisabled();
  // FR-MANAGE-2's target: the title's first 40 code points, trimmed (the scratch title is shorter).
  await dialog.getByRole('textbox', { name: `Type ${scratch.title} to confirm` }).fill(scratch.title);
  await expect(confirm).toBeEnabled();
  await page.screenshot({ path: resolve(manageDir(), 'delete-dialog.png') });
  await confirm.click();
  await expect(page.getByText('Course deleted.')).toBeVisible();
  await expect(group).toHaveCount(0);
  expect(await stateOf(scratch.courseId), 'deleted on the server').toBe('deleted');

  await page.goto('/settings');
  await page.getByRole('tab', { name: 'Data' }).click();
  const deleted = page.getByRole('region', { name: 'Recently deleted' });
  const item = deleted.getByRole('listitem').filter({ hasText: scratch.title });
  await expect(item).toBeVisible({ timeout: 30_000 });
  await page.screenshot({ path: resolve(manageDir(), 'recently-deleted.png'), fullPage: true });
  await item.getByRole('button', { name: 'Restore' }).click();
  await expect(deleted.getByText('Restored.')).toBeVisible();
  expect(await stateOf(scratch.courseId), 'restored on the server').toBe('active');
  await page.goto('/lessons');
  await expect(group.getByRole('heading', { level: 2 })).toHaveText(scratch.title, { timeout: 30_000 });
  results.manage = { ...(results.manage as object), flows: ['rename', 'archive', 'undo', 'unarchive', 'delete', 'restore'] };
});

test('manage: the scratch course is deleted again for the cleanup', async () => {
  onlyScratch();
  await softDeleteScratch();
  expect(await stateOf(scratch.courseId)).toBe('deleted');
});

// WEB-SESSION NFR-SESSION-2 [live] (FR-SESSION-14, INV-SESSION-5; e2e/live/session.sh runs this step alone): the lab resume
// path on the running stack. The chosen course is the home's (WEB-SESSION open point 2): the first course, by
// `course_position`, with a published lesson. Precondition, checked first and driving nothing: the home's step is `resume`,
// that is `GET /api/habit/plan` has `entry.kind` `resume` (no due card) and `GET /api/learner/routes` lists no route;
// otherwise the step fails with the named reason `precondition: due card` or `precondition: offered route`. Then
// `GET /api/habit/metrics`, the click on Resume and on Run in the browser, and the metrics again: the deltas of
// `first_action.count` and `first_action.within_nfr` are each +1 (the totals carry earlier entries). Spends nothing.
test('session: the lab resume path records one first action within the budget', async () => {
  only('session');
  test.setTimeout(120_000);
  type Metrics = { first_action: { count: number; within_nfr: number } };
  const rows = ((await (await api.get('/api/lessons')).json()) as { lessons: { course_id: string; latest_sha256: string | null; course_position?: number | null }[] }).lessons;
  const published = rows.filter((l) => l.latest_sha256 !== null).sort((a, b) => (a.course_position ?? Infinity) - (b.course_position ?? Infinity));
  expect(published.length, 'a published lesson to study').toBeGreaterThan(0);
  const course = published[0]!.course_id;
  const q = `?course_id=${encodeURIComponent(course)}`;
  const fail = (reason: string): never => {
    results.session = { ...(results.session as object), precondition_failed: reason };
    throw new Error(reason);
  };
  const plan = (await (await api.get(`/api/habit/plan${q}`)).json()) as { entry: { kind: string } };
  const routes = ((await (await api.get(`/api/learner/routes${q}`)).json()) as { routes: unknown[] }).routes;
  results.session = { course_id: course, plan_entry: plan.entry.kind, offered_routes: routes.length };
  if (plan.entry.kind === 'recall') fail('precondition: due card');
  if (plan.entry.kind === 'review' || routes.length > 0) fail('precondition: offered route');
  if (plan.entry.kind !== 'resume') fail(`precondition: the home's step is ${plan.entry.kind}, not resume`);
  const metrics = async () => ((await (await api.get(`/api/habit/metrics${q}`)).json()) as Metrics).first_action;
  const before = await metrics();

  const t0 = now();
  await page.goto('/');
  await page.getByRole('link', { name: 'Resume' }).click();
  await expect(page).toHaveURL(/\/lessons\/[^/]+#cell-/);
  await page.getByRole('button', { name: 'Run' }).first().click();
  let after = before;
  for (let i = 0; i < 40 && after.count === before.count; i += 1) {
    await sleep(500);
    after = await metrics();
  }
  const delta = { count: after.count - before.count, within_nfr: after.within_nfr - before.within_nfr };
  results.session = { ...(results.session as object), before, after, delta, wall_ms: Math.round(now() - t0) };
  expect(delta, 'first_action deltas after one lab resume').toEqual({ count: 1, within_nfr: 1 });
});

// SRV-TUTOR NFR-TUTOR-1..3 over the HTTP API (VEC-TUTOR-7): questions-v2 with v03 → t01 (40 independent questions),
// all asked from L02 without a cell (retrieval is book-wide), each polled every 0.5 s to a terminal state. Each run
// writes its own record file to READER_TUTOR_BENCH_DIR (default: the run's OUT) and asks only questions no earlier
// run file there recorded; READER_TUTOR_BENCH_FROM skips further by index. A 429 whose body code is
// daily_budget_exhausted stops the run (resume the next UTC day); the summary merges every run file. Numbers, states
// and ids only. The spend cap (VEC-TUTOR-7) is checked before every ask over every record in the directory, unmerged.
test('tutor-bench: the 40 bench questions over the HTTP API', async () => {
  only('tutor-bench');
  test.setTimeout(150 * 60_000);
  await ensureLesson();
  const set = benchSet(questions(), fixedQuestions());
  const setIds = set.map((q) => q.id);
  const dir = benchDir();
  mkdirSync(dir, { recursive: true });
  const from = Number(process.env.READER_TUTOR_BENCH_FROM ?? '0');
  const stamp = runStamp(new Date());
  const runFile = resolve(dir, `tutor-bench-${stamp}.json`);
  // goal_tutor_revision: the arm (off, all) or none for a run that predates the goal steps
  const framing = (process.env.READER_TUTOR_BENCH_FRAMING || undefined) as 'off' | 'all' | undefined;
  if (framing !== undefined) expect(['off', 'all'], 'READER_TUTOR_BENCH_FRAMING').toContain(framing);
  // Every other run file in the directory (the ledger), read again before each ask so concurrent runs see each other.
  const otherRuns = () => readdirSync(dir)
    .filter((f) => /^tutor-bench-.+\.json$/.test(f) && resolve(dir, f) !== runFile)
    .sort()
    .map((f) => (JSON.parse(readFileSync(resolve(dir, f), 'utf-8')) as { records: BenchRecord[] }).records);
  let prior = otherRuns();
  const records: BenchRecord[] = [];
  let stoppedAt: string | null = null;
  let stoppedBy: 'daily_cap' | 'spend_cap' | 'utc_day' | null = null;
  // goal_tutor_revision: per bench id, the goal version its answer read, whether it has a closing question, and its state
  const goalById: Record<string, { goal_version: number | null; closing_question: boolean; state: string }> = {};
  // The retrieval predictor (NFR-TUTOR-3, VEC-TUTOR-7): a gold page among the pages of find's L1 cards on the owner
  // channel at the tutor's budget, of the course material only. Spends nothing while the gate is never_judge.
  const goldInFind = async (q: { question: string; gold_pages: number[] }) => {
    const res = await post('/api/find', { q: q.question, budget: FIND_BUDGET });
    expect(res.status(), 'POST /api/find').toBe(200);
    const found = (await res.json()) as { cards: { id: string; layer: string }[]; judge_ran: boolean };
    expect(found.judge_ran, 'find ran no judge (gate never_judge, $0)').toBe(false);
    return hitsGold(findPages(found.cards, plan().material.sha256), q.gold_pages);
  };
  if (process.env.READER_TUTOR_BENCH_DRY === '1') {
    // The free pre-flight: the branch's find answers and the predictor for the 40; nothing asked, nothing written there.
    const materials = (await (await api.get('/api/materials')).json()) as { materials: { status: string }[] };
    const flags: boolean[] = [];
    for (const q of set) flags.push(await goldInFind(q));
    const goal = await goalGet(); // read only: the precondition the goal steps check, and the echoed framing
    results.tutor_bench_dry = {
      n: set.length, gold_in_find: flags.filter(Boolean).length,
      imported_materials: materials.materials.filter((m) => m.status === 'imported').length,
      spend_cap_usd: SPEND_CAP_USD, recorded_usd: +[...prior.flat()].reduce((a, r) => a + r.usd, 0).toFixed(6),
      may_ask: mayAsk([...prior.flat()]),
      framing: framing ?? null, goal_versions: goal.versions.length, goal_draft: isOpen(goal.draft),
      goal_reask: isOpen(goal.reask),
    };
    save();
    return;
  }
  // SRV-TUTOR FR-TUTOR-15: the records file is VEC-OBS-5 bench_results.tutor (the MLflow upload) and the summary
  // VEC-TUTOR-8 (a report): a header of ids and a bare commit sha, then numbers, states and flags only.
  const git = (...args: string[]) => execFileSync('git', args, { encoding: 'utf-8' }).trim();
  const header: BenchHeader = {
    date: new Date().toISOString().slice(0, 10), branch: git('rev-parse', '--abbrev-ref', 'HEAD'),
    commit: git('rev-parse', '--short=12', 'HEAD'), lesson_id: lessonId,
  };
  const report = () => {
    writeFileSync(runFile, `${JSON.stringify(recordsFile(header, records), null, 2)}\n`);
    // ids, integers, booleans and states only (the sidecar holds no text); the name pairs with the run file's stamp
    writeFileSync(resolve(dir, sidecarName(stamp)), `${JSON.stringify({
      framing: framing ?? null, goal_version_approved: approved?.version ?? null, by_id: goalById,
    }, null, 2)}\n`);
    const merged = mergeRuns([...prior, records]);
    // not `tutor-bench-*.json`: that pattern is the run files merged above
    writeFileSync(resolve(dir, `summary-tutor-bench-${header.date}.json`),
      `${JSON.stringify(summaryFile(header, merged, setIds, prior.length + 1), null, 2)}\n`);
    results.tutor_bench = {
      lesson_id: lessonId, dir_runs: prior.length + 1, from, stopped_at: stoppedAt, stopped_by: stoppedBy,
      asked_this_run: records.length, spend_cap_usd: SPEND_CAP_USD,
      recorded_usd: +[...prior.flat(), ...records].reduce((a, r) => a + r.usd, 0).toFixed(6),
      summary: summary(merged, setIds),
    };
    save();
  };
  // The goal state before any ask: with `off` no goal version; with `all` the approved synthetic version is current.
  let approved: ApproveRecord | null = null;
  if (framing !== undefined) {
    approved = framing === 'all' ? readJsonOr<ApproveRecord>(resolve(dir, APPROVE_FILE)) : null;
    const problem = framingPrecondition(framing, await goalGet(), approved);
    if (problem !== null) throw new Error(problem);
  }
  for (const q of set.slice(from)) {
    // The ledger again: a question any run file recorded (a pending one included) is never asked twice.
    prior = otherRuns();
    if (mergeRuns([...prior, records]).some((r) => r.id === q.id)) continue;
    // The UTC-day guard (C4): a question is asked only on the header's UTC date, so the run's spend stays in one daily cap.
    if (!utcDayOpen(header.date, new Date())) {
      stoppedAt = q.id;
      stoppedBy = 'utc_day';
      break;
    }
    const goldFound = await goldInFind(q);
    // Fail-closed: the pending record is on disk before the cap check and the ask, so a concurrent run's check sees
    // it, and a throw or a timeout after the ask leaves it counted ($0.30, never re-asked).
    const slot = records.length;
    records.push(pendingRecord(q, goldFound));
    report();
    // The spend cap (VEC-TUTOR-7): every record of every run in the directory, re-read now, and of this run, unmerged;
    // the own pending record stands for the one more question.
    prior = otherRuns();
    if (!mayAskWithPending(prior, records, slot)) {
      records.splice(slot, 1);
      stoppedAt = q.id;
      stoppedBy = 'spend_cap';
      break;
    }
    const body = { question: q.question };
    const t = now();
    let res = await post(`/api/lessons/${lessonId}/ask`, body);
    for (let tries = 0; res.status() === 409 && tries < 20; tries += 1) { // the previous row is still finalising
      await sleep(1000);
      res = await post(`/api/lessons/${lessonId}/ask`, body);
    }
    if (res.status() === 429) {
      const code = ((await res.json().catch(() => ({}))) as { error?: string }).error;
      expect(code, `ask ${q.id}: a 429 other than the daily cap`).toBe('daily_budget_exhausted');
      records.splice(slot, 1); // nothing was asked: the next UTC day asks it
      stoppedAt = q.id;
      stoppedBy = 'daily_cap';
      break;
    }
    expect(res.status(), `ask ${q.id}`).toBe(202);
    const qid = ((await res.json()) as { question_id: string }).question_id;
    records[slot] = { ...records[slot]!, question_id: qid };
    report();
    type Got = { state: string; grounded?: boolean;
      answer?: { insufficient: boolean; blocks: { supported: boolean; citations: { page: number }[] }[];
        gaps?: unknown[]; gaps_in_sources?: number; outcome?: string; goal_version?: number | null; closing_question?: unknown };
      usage?: { usd: number; output_tokens: number; thinking_tokens: number | null } };
    let got: Got = { state: 'queued' };
    while (got.state === 'queued' && now() - t < 630_000) {
      await sleep(500);
      got = (await (await api.get(`/api/lessons/${lessonId}/questions/${qid}`)).json()) as Got;
    }
    const blocks = got.answer?.blocks ?? [];
    const goalVersion = got.answer?.goal_version;
    const closing = got.answer?.closing_question;
    goalById[q.id] = {
      goal_version: typeof goalVersion === 'number' && Number.isInteger(goalVersion) ? goalVersion : null,
      closing_question: typeof closing === 'string' && closing.length > 0, state: got.state,
    };
    records[slot] = {
      id: q.id, chapter: q.chapter, question_id: qid, state: got.state, wall_s: +((now() - t) / 1000).toFixed(2),
      usd: got.usage?.usd ?? 0, output_tokens: got.usage?.output_tokens ?? 0, thinking_tokens: got.usage?.thinking_tokens ?? null,
      grounded: got.grounded === true, insufficient: got.answer?.insufficient === true, blocks: blocks.length,
      blocks_with_verified_quote: blocks.filter((b) => b.supported).length,
      gold_in_find: goldFound, gold_cited: hitsGold(blocks.flatMap((b) => b.citations.map((c) => c.page)), q.gold_pages),
      // SRV-TUTOR tutor_partial_v2 (VEC-TUTOR-7 as revised): flags and counts only, never the gap text
      gaps: got.answer?.gaps?.length ?? 0,
      outcome: outcomeOf(got.state, got.grounded === true, got.answer?.outcome),
      blocks_uncited: blocks.filter((b) => b.citations.length === 0).length,
      gaps_in_sources: got.answer?.gaps_in_sources ?? 0,
    };
    report();
  }
  report();
});

// goal_tutor_revision (NFR-TUTOR-3), step 1 of 3, $0: the bench's arm `all` needs the synthetic goal current on the bench
// course. The course must hold no goal version, draft or re-ask (the restore cannot bring those back, O4). The goal
// text comes from READER_TUTOR_BENCH_GOAL and is never printed; approve-goal.json keeps its hashes, ids and numbers.
test('tutor-bench-goal: approve the synthetic goal (consent.tutor) for the bench', async () => {
  only('tutor-bench-goal');
  await ensureLesson();
  const goalFile = process.env.READER_TUTOR_BENCH_GOAL ?? '';
  expect(goalFile, 'slice.sh --tutor-bench-goal FILE').not.toBe('');
  const before = await goalGet();
  const problem = goalPrecondition(before);
  if (problem !== null) throw new Error(problem);
  const raw = readFileSync(goalFile, 'utf-8');
  const fields = JSON.parse(raw) as { statement: string };
  const write = await post('/api/goal/versions', { course_id: courseId, base_version: null, action: 'edit', fields });
  expect(write.status(), 'POST /api/goal/versions').toBe(201);
  const posted = ((await write.json()) as { version: number }).version;
  const after = await goalGet();
  expect(Number.isInteger(after.current?.version), 'approved version is an integer').toBe(true);
  expect(after.current?.version, 'the GET shows the version the POST answered').toBe(posted);
  expect(after.current?.consent?.tutor, 'consent.tutor after approval').toBe(true);
  const approve: ApproveRecord = {
    course_id: courseId, version: posted, goal_file_sha256: sha256Hex(raw),
    statement_sha256: statementSha(fields.statement), at: new Date().toISOString(),
  };
  const dir = benchDir();
  mkdirSync(dir, { recursive: true });
  writeFileSync(resolve(dir, APPROVE_FILE), `${JSON.stringify(approve, null, 2)}\n`);
  results.tutor_bench_goal = { version: approve.version, versions_before: before.versions.length };
  save();
});

// goal_tutor_revision (NFR-TUTOR-3), step 3 of 3, $0, in its own invocation (DELETE /api/goal is recent_session, 600 s).
// It deletes only the synthetic goal this bench approved: restoreGuard passes or nothing is deleted (C6). A re-run after
// success exits at once and writes nothing.
test('tutor-bench-restore: delete the synthetic goal alone, behind the guard', async () => {
  only('tutor-bench-restore');
  await ensureLesson();
  const dir = benchDir();
  const restoreFile = resolve(dir, RESTORE_FILE);
  const before = await goalGet();
  const done = readJsonOr<{ deleted?: boolean }>(restoreFile);
  if (done?.deleted === true && before.versions.length === 0) return;
  const verdict = restoreGuard(readJsonOr<ApproveRecord>(resolve(dir, APPROVE_FILE)), courseId, before);
  if (!verdict.ok) {
    // A refusal never touches restore-goal.json, so a success record cannot be erased by a later refusal.
    writeFileSync(resolve(dir, refusedName(runStamp(new Date()))),
      `${JSON.stringify({ deleted: false, refused: verdict.refused, versions: before.versions.length }, null, 2)}\n`);
    throw new Error(`restore refused: not the synthetic goal alone (${verdict.refused})`);
  }
  const me = await api.get('/api/me');
  expect(me.status(), 'the owner session signs in').toBe(200);
  const handle = ((await me.json()) as { handle: string }).handle;
  const del = await api.delete(`/api/goal?course_id=${courseId}`, { data: { confirm: handle }, headers: { Origin: new URL(test.info().project.use.baseURL!).origin } });
  expect(del.status(), 'DELETE /api/goal').toBe(204);
  const after = await goalGet();
  expect(after.versions.length, 'goal versions after the restore').toBe(0);
  expect(after.current, 'current goal after the restore').toBeNull();
  expect(isOpen(after.draft), 'draft after the restore').toBe(false);
  writeFileSync(restoreFile, `${JSON.stringify({ deleted: true, versions: 0, at: new Date().toISOString() }, null, 2)}\n`);
  results.tutor_bench_restore = { deleted: true, versions: 0 };
  save();
});

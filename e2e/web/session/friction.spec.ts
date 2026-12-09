// @trace FR-SESSION-6 FR-SESSION-14 NFR-SESSION-1 NFR-SESSION-2 INV-SESSION-5 VEC-SESSION-2
// [browser] The friction paths of VEC-SESSION-2 (spec/fixtures/WEB-SESSION/friction.yaml), each against the test server's
// stub API with no added latency: the first study action posts one habit entry whose `interactions` is the path's count
// and whose `elapsed_ms` is within NFR-SESSION-2; every `budget: true` path is within NFR-SESSION-1. The thresholds are
// read from the spec (ADR-0010's Easy row, accepted by the owner 2026-12-08).
import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { parse } from 'yaml';

const spec = parse(readFileSync(join(__dirname, '..', '..', '..', 'spec/modules/WEB-SESSION.yaml'), 'utf8')) as { nfr: { id: string; threshold: number }[] };
const MAX_INTERACTIONS = spec.nfr.find((n) => n.id === 'NFR-SESSION-1')!.threshold;
const MAX_ELAPSED_MS = spec.nfr.find((n) => n.id === 'NFR-SESSION-2')!.threshold;

const COURSE = '11111111-1111-4111-8111-111111111111';
const A1 = 'a1000000-0000-4000-8000-000000000001';
const A2 = 'a1000000-0000-4000-8000-000000000002';

// `focused`: the item renders in place with its field focused (VEC-SESSION-2), so typing waits for that field.
// `visible`: a button is on the page; `back`: the browser's Back (a navigation that is no step control's).
type Step = { click: string; role?: 'link' | 'button' } | { visible: string } | { back: true } | { focused: string } | { type: string } | { press: string };
interface Path {
  id: string;
  /** The test server's named learner state (`POST /__test__/<state>`), `reset` for its default. */
  state: string;
  pointer?: { lesson_id: string; cell_id: string };
  steps: Step[];
  interactions: number;
  /** One habit entry per session that has a study action. */
  entries: number;
  budget: boolean;
}
const resume: Step = { click: 'Resume', role: 'link' };
const PATHS: Path[] = [
  { id: 'recall', state: 'recall-first', steps: [{ click: 'Show answer' }, { click: 'Good' }], interactions: 2, entries: 1, budget: true },
  { id: 'lab-resume-pointer', state: 'no-route', pointer: { lesson_id: A2, cell_id: 'lab-a2' }, steps: [resume, { click: 'Run' }], interactions: 2, entries: 1, budget: true },
  { id: 'first-time-lab', state: 'no-route', steps: [resume, { click: 'Run' }], interactions: 2, entries: 1, budget: true },
  { id: 'first-time-choice', state: 'first-choice', steps: [resume, { click: 'Safety' }], interactions: 2, entries: 1, budget: true },
  { id: 'review-choice', state: 'reset', steps: [{ click: 'Start review' }, { click: 'Safety' }], interactions: 2, entries: 1, budget: true },
  { id: 'review-number', state: 'review-number', steps: [{ click: 'Start review' }, { focused: 'Your number' }, { type: '3' }, { press: 'Enter' }], interactions: 2, entries: 1, budget: true },
  { id: 'review-exact', state: 'review-exact', steps: [{ click: 'Start review' }, { focused: 'Your answer' }, { type: 'Raft' }, { press: 'Enter' }], interactions: 2, entries: 1, budget: true },
  { id: 'review-self', state: 'review-self', steps: [{ click: 'Start review' }, { click: 'Show the answer' }, { click: 'I was right' }], interactions: 3, entries: 1, budget: false },
  { id: 'second-card-other-lesson', state: 'recall-a2-then-a1', steps: [{ click: 'Show answer' }, { click: 'Good' }, { click: 'Show answer' }, { click: 'Good' }], interactions: 2, entries: 2, budget: true },
  // Back right after the resume starts a new window: the second Resume and Run are 2, not 3 (FR-SESSION-14).
  { id: 'resume-back-resume', state: 'no-route', pointer: { lesson_id: A2, cell_id: 'lab-a2' }, steps: [resume, { visible: 'Run' }, { back: true }, resume, { click: 'Run' }], interactions: 2, entries: 1, budget: true },
  // The card and the resume are one lesson: the home ends the card's session at the resume navigation (FR-SESSION-14).
  {
    id: 'recall-then-resume-same-lesson',
    state: 'recall-a2-first',
    pointer: { lesson_id: A2, cell_id: 'lab-a2' },
    steps: [{ click: 'Show answer' }, { click: 'Good' }, resume, { click: 'Run' }],
    interactions: 2,
    entries: 2,
    budget: true,
  },
  {
    id: 'recall-then-resume',
    state: 'recall-a2-first',
    pointer: { lesson_id: A1, cell_id: 'lab-a1' },
    steps: [{ click: 'Show answer' }, { click: 'Good' }, resume, { click: 'Run' }],
    interactions: 2,
    entries: 2,
    budget: true,
  },
];

interface Entry {
  id: string;
  course_id: string;
  session_id: string;
  interactions: number;
  elapsed_ms: number;
}

const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

/** Sets the path's state and pointer, loads `/`, runs the steps and returns the habit entries posted. */
const run = async (page: Page, request: APIRequestContext, path: Path): Promise<Entry[]> => {
  await request.post('/__test__/reset');
  if (path.state !== 'reset') await request.post(`/__test__/${path.state}`);
  await page.goto('/');
  if (path.pointer !== undefined) {
    const me = (await (await request.get('/api/me')).json()) as { id: string };
    await page.evaluate(([key, value]) => localStorage.setItem(key!, value!), [`reader.session.resume.${me.id}`, JSON.stringify({ course_id: COURSE, ...path.pointer })]);
  }
  // The window starts at the page load: load again so the setup above is not in it.
  const entries: Entry[] = [];
  await page.route('**/api/habit/entries', async (route) => {
    entries.push(route.request().postDataJSON() as Entry);
    await route.continue();
  });
  await page.reload();
  for (const step of path.steps) {
    if ('click' in step) await page.getByRole(step.role ?? 'button', { name: step.click }).first().click();
    else if ('visible' in step) await expect(page.getByRole('button', { name: step.visible }).first()).toBeVisible();
    else if ('back' in step) await page.goBack();
    else if ('focused' in step) await expect(page.getByLabel(step.focused)).toBeFocused();
    else if ('type' in step) await page.keyboard.type(step.type);
    else await page.keyboard.press(step.press);
  }
  await expect.poll(() => entries.length).toBe(path.entries);
  // no further entry for the same sessions
  await page.waitForTimeout(500);
  expect(entries).toHaveLength(path.entries);
  return entries;
};

test.afterEach(async ({ request }) => {
  await request.post('/__test__/reset');
});

test('the thresholds are ADR-0010 Easy row: 2 interactions and 10 000 ms', () => {
  expect([MAX_INTERACTIONS, MAX_ELAPSED_MS]).toEqual([2, 10_000]);
});

for (const path of PATHS) {
  test(`VEC-SESSION-2 ${path.id}: the first study action posts interactions ${path.interactions}${path.budget ? ' within the budget' : ' (outside the budget)'} (FR-SESSION-14, INV-SESSION-5, NFR-SESSION-1, NFR-SESSION-2)`, async ({ page, request }) => {
    const entries = await run(page, request, path);
    // the last entry is the last session's (the recall paths with two sessions post one entry each)
    const last = entries[entries.length - 1]!;
    expect(last.interactions).toBe(path.interactions);
    if (path.budget) expect(last.interactions).toBeLessThanOrEqual(MAX_INTERACTIONS);
    else expect(last.interactions).toBeGreaterThan(MAX_INTERACTIONS);
    for (const e of entries) {
      expect(e.elapsed_ms).toBeGreaterThanOrEqual(0);
      expect(e.elapsed_ms).toBeLessThanOrEqual(MAX_ELAPSED_MS);
    }
    if (path.entries === 2) expect(entries[0]!.interactions).toBe(2);
  });
}

test('FR-SESSION-14: the posted entry equals the counted values; the api stub sees one post per session', async ({ page, request }) => {
  const entries = await run(page, request, PATHS[0]!);
  const [entry] = entries as [Entry];
  expect(Object.keys(entry).sort()).toEqual(['course_id', 'elapsed_ms', 'id', 'interactions', 'session_id']);
  expect(entry.id).toMatch(UUID_V4);
  expect(entry.session_id).toMatch(UUID_V4);
  expect(entry.course_id).toBe(COURSE);
  expect(entry.interactions).toBe(2);
  expect(Number.isInteger(entry.elapsed_ms)).toBe(true);
  // `run` waited for the one expected entry and then 500 ms more: the stub saw one post for the one session.
  expect(entries).toHaveLength(1);
});

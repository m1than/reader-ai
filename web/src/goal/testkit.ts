// Test helper for SRV-GOAL's web revision (not imported by the app): VEC-GOAL-9's bodies (spec/fixtures/SRV-GOAL/
// web-bodies.json) with their variants expanded, and a fake fetch that answers the goal routes, `/api/me`,
// `/api/lessons` and `/api/courses` and records every request, so tests read the request oracle.
import { readJson } from '../app/testing/fixtures';

type Obj = Record<string, unknown>;

export interface GoalFixture {
  ids: { course: string; course_no_goal: string; course_draft: string; lessons: string[]; intake: string; reask: string; material: string };
  views: Record<string, Obj>;
  variants: Record<string, { base: string; set?: Obj; set_current?: Obj }>;
  sequence: string[];
  attach: { attached: Obj; not_attached: Obj };
  approved: Obj;
  version_created: Obj;
  page: { with_goal: Obj; flags_on: Obj; without_goal: Obj; with_draft: Obj };
  reask: Record<string, Obj>;
  reask_answer: Obj;
  reask_answer_adjust: Obj;
  reask_answer_drop_part: Obj;
  errors: Record<string, { status: number; body: Obj }>;
}

const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v)) as T;

export const goalFixture = (): GoalFixture => readJson<GoalFixture>('spec/fixtures/SRV-GOAL/web-bodies.json');

/** A body by name: a `views` name, `page.<name>`, or a `variants` name expanded on its base. */
export const body = (name: string, fx: GoalFixture = goalFixture()): Obj => {
  if (name in fx.views) return clone(fx.views[name]!);
  if (name.startsWith('page.')) return clone((fx.page as unknown as Record<string, Obj>)[name.slice(5)]!);
  const v = fx.variants[name];
  if (!v) throw new Error(`no body ${name}`);
  const out = { ...body(v.base, fx), ...clone(v.set ?? {}) };
  if (v.set_current) out.current = { ...(out.current as Obj), ...clone(v.set_current) };
  return out;
};

/** Every body of VEC-GOAL-9 a 2xx route answers, by a descriptive name, with the client method that parses it. */
export const allBodies = (fx: GoalFixture = goalFixture()): Array<{ name: string; kind: 'view' | 'start' | 'page' | 'reask' | 'reask_answer' | 'attach' | 'version'; body: Obj }> => [
  ...Object.keys(fx.views).map((n) => ({ name: `views.${n}`, kind: n === 'start' ? ('start' as const) : ('view' as const), body: body(n, fx) })),
  { name: 'variants.summary_capped', kind: 'view', body: body('summary_capped', fx) },
  ...(['with_goal', 'without_goal', 'with_draft'] as const).map((n) => ({ name: `page.${n}`, kind: 'page' as const, body: body(`page.${n}`, fx) })),
  { name: 'page.flags_on', kind: 'page', body: { ...body('page.with_goal', fx), flags: clone(fx.page.flags_on) } },
  ...['page_with_open_reask', 'page_goal_and_draft', 'page_minimal_goal'].map((n) => ({ name: `variants.${n}`, kind: 'page' as const, body: body(n, fx) })),
  ...Object.keys(fx.reask).map((n) => ({ name: `reask.${n}`, kind: 'reask' as const, body: clone(fx.reask[n]!) })),
  { name: 'reask_answer', kind: 'reask_answer', body: clone(fx.reask_answer) },
  { name: 'reask_answer_adjust', kind: 'reask_answer', body: clone(fx.reask_answer_adjust) },
  { name: 'reask_answer_drop_part', kind: 'reask_answer', body: clone(fx.reask_answer_drop_part) },
  { name: 'attach.attached', kind: 'attach', body: clone(fx.attach.attached) },
  { name: 'attach.not_attached', kind: 'attach', body: clone(fx.attach.not_attached) },
  { name: 'approved', kind: 'version', body: clone(fx.approved) },
];

/** Every copy of `value` with one key removed, at every object depth (arrays are walked, their items kept). */
export const withoutOneKey = (value: unknown): Array<{ path: string; value: unknown }> => {
  const out: Array<{ path: string; value: unknown }> = [];
  const walk = (v: unknown, path: string, rebuild: (inner: unknown) => unknown) => {
    if (Array.isArray(v)) {
      v.forEach((item, i) => walk(item, `${path}[${i}]`, (inner) => rebuild(v.map((x, j) => (j === i ? inner : x)))));
      return;
    }
    if (v === null || typeof v !== 'object') return;
    const o = v as Obj;
    for (const k of Object.keys(o)) {
      const rest = { ...o };
      delete rest[k];
      out.push({ path: `${path}.${k}`, value: rebuild(rest) });
      walk(o[k], `${path}.${k}`, (inner) => rebuild({ ...o, [k]: inner }));
    }
  };
  walk(value, '$', (inner) => inner);
  return out;
};

export interface Req {
  method: string;
  path: string;
  body: unknown;
}
export type Answer = { status: number; body?: unknown };
export type Override = Answer | ((req: Req) => Answer | undefined);

const json = (status: number, b?: unknown) =>
  b === undefined ? new Response(null, { status }) : new Response(JSON.stringify(b), { status, headers: { 'Content-Type': 'application/json' } });

export const ME = { id: '0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10', handle: 'ivan', role: 'owner', display_name: 'Ivan', consent: { evaluation: true, tuning: false } };

/** The course's lessons as the app's list route answers them (WEB-UI's LessonSummary). */
export const lessonsBody = (fx: GoalFixture = goalFixture()) => ({
  lessons: fx.ids.lessons.map((id, i) => ({
    lesson_id: id,
    course_id: fx.ids.course,
    course_title: 'Synthetic course',
    ordinal: i + 1,
    title: `Synthetic lesson ${i + 1}`,
    status: 'published',
    latest_sha256: null,
    updated_at: '2026-12-06T10:00:00Z',
    done: i === 0,
  })),
});

export interface GoalServer {
  fetch: typeof fetch;
  log: Req[];
  writes: () => Req[];
  to: (...prefixes: string[]) => Req[];
}

/** A fake fetch. The intake walks `sequence` on each accepted step; `overrides` keys are "<METHOD> <path with query>"
 * or "<METHOD> <path>". */
export const goalServer = (opts: { overrides?: Record<string, Override> | undefined; fx?: GoalFixture; start?: string } = {}): GoalServer => {
  const fx = opts.fx ?? goalFixture();
  const log: Req[] = [];
  let at = Math.max(0, fx.sequence.indexOf(opts.start ?? 'start'));
  // The server's step counter: every state change bumps it, a consent toggle and an attach included (FR-GOAL-5).
  let step = 1;
  let started = false;
  let consent: boolean | null = null;
  const view = () => {
    const name = fx.sequence[at]!;
    const v = body(name, fx);
    v.step = step;
    if (consent !== null) v.consent_intake = consent;
    delete v.frame;
    delete v.consent_texts;
    return v;
  };
  const route = (req: Req): Answer => {
    const [path, query = ''] = req.path.split('?');
    const q = new URLSearchParams(query);
    for (const key of [`${req.method} ${req.path}`, `${req.method} ${path}`]) {
      const o = opts.overrides?.[key];
      const a = typeof o === 'function' ? o(req) : o;
      if (a) return a;
    }
    if (req.method === 'GET' && path === '/api/me') return { status: 200, body: ME };
    if (req.method === 'GET' && path === '/api/lessons') return { status: 200, body: lessonsBody(fx) };
    if (req.method === 'GET' && path === '/api/courses')
      return { status: 200, body: { courses: [{ course_id: fx.ids.course, title: 'Synthetic course', material_id: fx.ids.material }] } };
    if (path === '/api/goal/intakes' && req.method === 'POST') {
      const fresh = !started;
      started = true;
      const v = { ...view(), frame: fx.views.start!.frame, consent_texts: fx.views.start!.consent_texts };
      return { status: fresh ? 201 : 200, body: v };
    }
    const intake = /^\/api\/goal\/intakes\/([^/]+)(\/[a-z]+)?$/.exec(path!);
    if (intake) {
      if (req.method === 'GET') return { status: 200, body: view() };
      if (req.method === 'DELETE') return { status: 204 };
      step += 1;
      if (intake[2] === '/approve') {
        at = fx.sequence.indexOf('closed');
        return { status: 201, body: fx.approved };
      }
      if (intake[2] === '/consent') {
        consent = Boolean((req.body as Obj).intake);
        return { status: 200, body: view() };
      }
      if (intake[2] === '/done') at = fx.sequence.indexOf('summary');
      if (intake[2] === '/redo') at = fx.sequence.indexOf('start');
      if (intake[2] === '/steps') {
        if ((req.body as Obj).step !== step - 1) {
          step -= 1;
          return fx.errors.step_stale!;
        }
        at = Math.min(at + 1, fx.sequence.length - 1);
      }
      return { status: 200, body: view() };
    }
    if (path === '/api/goal/attach') {
      if (!started) return { status: 200, body: fx.attach.not_attached };
      step += 1; // attach is a state change of the intake (FR-GOAL-5, -12)
      return { status: 200, body: fx.attach.attached };
    }
    if (path === '/api/goal' && req.method === 'GET') {
      const c = q.get('course_id');
      if (c === fx.ids.course) return { status: 200, body: body('page.with_goal', fx) };
      if (c === fx.ids.course_no_goal) return { status: 200, body: body('page.without_goal', fx) };
      if (c === fx.ids.course_draft) return { status: 200, body: body('page.with_draft', fx) };
      return fx.errors.course_unknown!;
    }
    if (path === '/api/goal' && req.method === 'DELETE') return { status: 204 };
    if (path === '/api/goal/versions') return { status: 201, body: fx.version_created };
    if (path === '/api/goal/reasks') return { status: 200, body: fx.reask.none };
    if (/^\/api\/goal\/reasks\/[^/]+$/.test(path!)) {
      const a = (req.body as Obj).answer;
      return { status: 200, body: a === 'yes' ? fx.reask_answer : a === 'adjust' ? fx.reask_answer_adjust : fx.reask_answer_drop_part };
    }
    return { status: 404, body: { error: 'not_found' } };
  };
  const fetchFn = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const raw = init?.body;
    let parsed: unknown = undefined;
    if (typeof raw === 'string') {
      try {
        parsed = JSON.parse(raw);
      } catch {
        parsed = raw;
      }
    }
    const req: Req = { method: (init?.method ?? 'GET').toUpperCase(), path: String(input), body: parsed };
    log.push(req);
    const a = route(req);
    return json(a.status, a.body);
  }) as typeof fetch;
  return {
    fetch: fetchFn,
    log,
    writes: () => log.filter((r) => r.method !== 'GET'),
    to: (...prefixes) => log.filter((r) => prefixes.some((p) => r.path.startsWith(p))),
  };
};

/** The app's services over a fake fetch, for rendering goal components outside AppRoot (wrap with
 * `ServicesContext.Provider` and a `QueryClientProvider`). */
export const servicesFor = async (server: GoalServer) => {
  const { createApi } = await import('../app/api');
  const deps = { fetch: server.fetch, onUnauthorized: () => undefined };
  return { api: createApi(deps), notify: () => undefined, navigateAway: () => undefined, http: deps };
};

/** An error body of VEC-GOAL-9 as an override answer. */
export const refusal = (code: string, fx: GoalFixture = goalFixture()): Answer => {
  const e = fx.errors[code];
  if (!e) throw new Error(`no error ${code}`);
  return e;
};

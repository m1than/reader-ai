// @trace FR-GOAL-25 VEC-GOAL-9
// SRV-GOAL's web client: each method's request, every VEC-GOAL-9 body parsed, every one-key-removed variant refused
// (at every object depth), the 401 split, `network` and `http_<status>`.
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '../app/api';
import { load } from '../app/testing/load';
import { allBodies, goalFixture, withoutOneKey } from './testkit';

type Mod = typeof import('./api');
type GoalApi = import('./api').GoalApi;

const fx = goalFixture();
const C = fx.ids.course;
const I = fx.ids.intake;
const R = fx.ids.reask;

const json = (status: number, body?: unknown) =>
  body === undefined ? new Response(null, { status }) : new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

const client = async (answer: () => Response, onUnauthorized = vi.fn()) => {
  const { createGoalApi } = await load<Mod>(() => import('./api'));
  expect(createGoalApi).toBeTypeOf('function');
  const calls: Array<{ path: string; method: string; body: unknown; headers: unknown; credentials: unknown }> = [];
  const fetchFn = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({
      path: String(input),
      method: init?.method ?? 'GET',
      body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined,
      headers: init?.headers,
      credentials: init?.credentials,
    });
    return answer();
  }) as typeof fetch;
  return { api: createGoalApi({ fetch: fetchFn, onUnauthorized }), calls, onUnauthorized };
};

const parserFor = (kind: string): ((api: GoalApi) => Promise<unknown>) => {
  switch (kind) {
    case 'start':
      return (api) => api.start({ material_id: 'm', course_title: 't', language: 'en', consent_intake: false });
    case 'view':
      return (api) => api.intake(I);
    case 'page':
      return (api) => api.page(C, 'en');
    case 'reask':
      return (api) => api.reask(C);
    case 'reask_answer':
      return (api) => api.answerReask(R, 'yes');
    case 'attach':
      return (api) => api.attach('m', C);
    default:
      return (api) => api.approve(I, { statement: 's' });
  }
};

describe('the goal client (FR-GOAL-25)', () => {
  it('sends each method to its route with its method and body', async () => {
    const { api, calls } = await client(() => json(200, fx.views.start));
    const quiet = (p: Promise<unknown>) => p.catch(() => undefined);
    await quiet(api.start({ material_id: 'up-1', course_title: 'Synthetic', language: 'ru', consent_intake: false }));
    await quiet(api.start({ course_id: C, language: 'en', consent_intake: false }));
    await quiet(api.intake(I));
    await quiet(api.step(I, { step: 3, answer: 'x' }));
    await quiet(api.consent(I, true));
    await quiet(api.done(I));
    await quiet(api.redo(I, 'Q2'));
    await quiet(api.approve(I, { statement: 's' }));
    await quiet(api.attach('up-1', C));
    await quiet(api.page(C, 'ru'));
    await quiet(api.version({ course_id: C, base_version: 2, action: 'withdraw' }));
    await quiet(api.reask(C));
    await quiet(api.answerReask(R, 'adjust'));
    await quiet(api.remove(C, 'ivan'));
    expect(calls.map((c) => [c.method, c.path, c.body])).toEqual([
      ['POST', '/api/goal/intakes', { material_id: 'up-1', course_title: 'Synthetic', language: 'ru', consent_intake: false }],
      ['POST', '/api/goal/intakes', { course_id: C, course_title: '', language: 'en', consent_intake: false }],
      ['GET', `/api/goal/intakes/${I}`, undefined],
      ['POST', `/api/goal/intakes/${I}/steps`, { step: 3, answer: 'x' }],
      ['POST', `/api/goal/intakes/${I}/consent`, { intake: true }],
      ['POST', `/api/goal/intakes/${I}/done`, {}],
      ['POST', `/api/goal/intakes/${I}/redo`, { slot: 'Q2' }],
      ['POST', `/api/goal/intakes/${I}/approve`, { statement: 's' }],
      ['POST', '/api/goal/attach', { material_id: 'up-1', course_id: C }],
      ['GET', `/api/goal?course_id=${C}&language=ru`, undefined],
      ['POST', '/api/goal/versions', { course_id: C, base_version: 2, action: 'withdraw' }],
      ['POST', '/api/goal/reasks', { course_id: C }],
      ['POST', `/api/goal/reasks/${R}`, { answer: 'adjust' }],
      ['DELETE', `/api/goal?course_id=${C}`, { confirm: 'ivan' }],
    ]);
    for (const c of calls) expect(c.credentials).toBe('same-origin');
    for (const c of calls.filter((x) => x.body !== undefined)) expect(c.headers).toEqual({ 'Content-Type': 'application/json' });
  });

  it('encodes path ids and query values', async () => {
    const { api, calls } = await client(() => json(404, { error: 'intake_unknown' }));
    await api.intake('a/b?c').catch(() => undefined);
    await api.page('x&y=z', 'en').catch(() => undefined);
    expect(calls.map((c) => c.path)).toEqual(['/api/goal/intakes/a%2Fb%3Fc', '/api/goal?course_id=x%26y%3Dz&language=en']);
  });

  it('parses every VEC-GOAL-9 body', async () => {
    const bodies = allBodies(fx);
    expect(bodies.length).toBeGreaterThan(25);
    for (const b of bodies) {
      const { api } = await client(() => json(b.kind === 'start' ? 201 : 200, b.body));
      await expect(parserFor(b.kind)(api), b.name).resolves.toBeDefined();
    }
  });

  it('refuses every body with one key removed, at every depth', async () => {
    let checked = 0;
    for (const b of allBodies(fx)) {
      // `chips` is a record keyed by the slot's chip (FR-GOAL-5): `{}` is a valid value, so its keys are not required.
      for (const variant of withoutOneKey(b.body).filter((x) => !/\.chips\.[a-z_]+$/.test(x.path))) {
        const { api } = await client(() => json(200, variant.value));
        const outcome = await parserFor(b.kind)(api).then(
          () => 'accepted',
          (e: unknown) => (e instanceof ApiError ? e.code : 'other'),
        );
        expect(outcome, `${b.name} without ${variant.path}`).toBe('bad_response');
        checked += 1;
      }
    }
    expect(checked).toBeGreaterThan(300);
  });

  it('answers a 204 delete with no value', async () => {
    const { api } = await client(() => json(204));
    await expect(api.remove(C, 'ivan')).resolves.toBeUndefined();
  });

  it('maps errors: the body code, http_<status>, network; 401 redirects unless reauth_required', async () => {
    let r = await client(() => json(409, { error: 'step_stale' }));
    await expect(r.api.intake(I)).rejects.toMatchObject({ status: 409, code: 'step_stale' });
    r = await client(() => new Response('oops', { status: 502 }));
    await expect(r.api.intake(I)).rejects.toMatchObject({ status: 502, code: 'http_502' });
    const { createGoalApi } = await load<Mod>(() => import('./api'));
    const down = createGoalApi({ fetch: (async () => Promise.reject(new TypeError('down'))) as unknown as typeof fetch, onUnauthorized: vi.fn() });
    await expect(down.intake(I)).rejects.toMatchObject({ code: 'network' });
    r = await client(() => json(401, { error: 'unauthenticated' }));
    await expect(r.api.page(C, 'en')).rejects.toMatchObject({ status: 401, code: 'unauthenticated' });
    expect(r.onUnauthorized).toHaveBeenCalledTimes(1);
    r = await client(() => json(401, { error: 'reauth_required' }));
    await expect(r.api.remove(C, 'ivan')).rejects.toMatchObject({ status: 401, code: 'reauth_required' });
    expect(r.onUnauthorized).not.toHaveBeenCalled();
  });

  it('reads a course’s material from the course list; null when it has none or is not listed', async () => {
    const list = { courses: [{ course_id: C, title: 'Synthetic course', material_id: 'synthetic-plan' }, { course_id: 'c2', title: 'B', material_id: null }] };
    const { api, calls } = await client(() => json(200, list));
    await expect(api.courseMaterial(C)).resolves.toBe('synthetic-plan');
    await expect(api.courseMaterial('c2')).resolves.toBeNull();
    await expect(api.courseMaterial('nope')).resolves.toBeNull();
    expect(calls[0]!.path).toBe('/api/courses');
  });
});

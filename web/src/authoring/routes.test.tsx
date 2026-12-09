// @trace FR-AUTHORING-1 FR-UI-38 INV-AUTHORING-5
// The two owner-only routes (WEB-AUTHORING FR-AUTHORING-1; WEB-UI FR-UI-38) through AppRoot with a stub fetch: the owner
// gets each screen as a lazy chunk; a learner and a malformed id get the not-found view with no authoring request.
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { load } from '../app/testing/load';

afterEach(cleanup);

const owner = { id: '0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10', handle: 'ivan', role: 'owner', display_name: 'Ivan', consent: { evaluation: true, tuning: false } };
const learner = { ...owner, handle: 'anna', role: 'learner', display_name: 'Anna' };
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

const mount = async (path: string, me: unknown) => {
  const { AppRoot } = await load(() => import('../app/AppRoot'));
  const calls: string[] = [];
  const fetchFn = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    calls.push(url);
    if (url === '/api/me') return json(200, me);
    if (url === '/api/courses/c-fixture/sectors')
      return json(200, { approved: null, proposals: [], lessons: [{ plan_lesson_id: 'L02', lesson_id: 'w02', title: 'Fixture lesson W02' }] });
    if (url === '/api/compiles/run-1') return json(200, { run_id: 'run-1', lesson_id: 'w02', state: 'converged', cap_usd: '8.00', steps: [], spent_usd: '1.00', refusals: [], latest_sha256: null, error: null, g2_state: 'waiting', g2: { publishable: true, failing: [], blocking_open: 0 } });
    return json(404, { error: 'not_found' });
  });
  await act(async () => {
    render(<AppRoot initialPath={path} fetch={fetchFn as unknown as typeof fetch} navigateAway={vi.fn()} manageSlot={null} />);
  });
  return calls;
};

describe('the owner gets the review screens', () => {
  it('/courses/$courseId/sectors renders the G1 screen', async () => {
    await mount('/courses/c-fixture/sectors', owner);
    expect(await screen.findByText('No approved sectors yet', {}, { timeout: 4000 })).toBeTruthy();
  });

  it('/compiles/$runId/review renders the G2 screen', async () => {
    await mount('/compiles/run-1/review', owner);
    expect(await screen.findByRole('button', { name: 'Publish this revision' }, { timeout: 4000 })).toBeTruthy();
  });
});

describe('everyone else gets not-found with no authoring request', () => {
  it('a learner on either path sends only the /api/me request', async () => {
    for (const path of ['/courses/c-fixture/sectors', '/compiles/run-1/review']) {
      const calls = await mount(path, learner);
      await waitFor(() => expect(screen.getByRole('main').textContent).toMatch(/not found/i));
      expect(calls.filter((c) => /\/api\/(courses|compiles)\//.test(c))).toEqual([]);
      cleanup();
    }
  });

  it('a malformed id renders not-found with no request to the authoring routes', async () => {
    const calls = await mount('/courses/%20bad%20id/sectors', owner);
    await waitFor(() => expect(screen.getByRole('main').textContent).toMatch(/not found/i));
    expect(calls.filter((c) => /\/api\/(courses|compiles)\//.test(c))).toEqual([]);
  });

  it('a malformed run id renders not-found with no request to the authoring routes', async () => {
    const calls = await mount('/compiles/%20bad%20id/review', owner);
    await waitFor(() => expect(screen.getByRole('main').textContent).toMatch(/not found/i));
    expect(calls.filter((c) => /\/api\/(courses|compiles)\//.test(c))).toEqual([]);
  });
});

describe('the lazy chunks load the authoring catalogues', () => {
  it('routes.tsx names the authoring area in both lazy routes', () => {
    const source = readFileSync(join(__dirname, '../app/routes.tsx'), 'utf8');
    expect(source).toMatch(/import\('\.\.\/authoring\/sectors\/SectorsPage'\)[^)]*\)[\s\S]*?\['authoring'\]/);
    expect(source).toMatch(/import\('\.\.\/authoring\/review\/ReviewPage'\)[^)]*\)[\s\S]*?\['authoring'\]/);
  });
});

// @trace FR-UI-3 FR-UI-13 FR-UI-15
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { load } from './testing/load';

// Red: WEB-UI session_revision (FR-UI-3 routes, FR-UI-13 and FR-UI-15 on `/`). `/` is WEB-SESSION's home.
const me = { id: '0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10', handle: 'ivan', role: 'owner', display_name: 'Ivan', consent: { evaluation: true, tuning: false } };
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

const mount = async (path: string, routes: Record<string, () => Response>) => {
  const { AppRoot } = await load(() => import('./AppRoot'));
  const urls: string[] = [];
  const fetchFn = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    urls.push(url);
    return routes[url]?.() ?? json(404, { error: 'not_found' });
  });
  await act(async () => {
    render(<AppRoot initialPath={path} fetch={fetchFn as unknown as typeof fetch} navigateAway={vi.fn()} />);
  });
  return { urls };
};

afterEach(cleanup);

describe('session routes (FR-UI-3)', () => {
  it('renders the home at / through its lazy route', async () => {
    await mount('/', { '/api/me': () => json(200, me), '/api/lessons': () => json(200, { lessons: [] }), '/api/habit/plan': () => json(200, {}) });
    expect(await screen.findByRole('region', { name: /next step/i })).toBeTruthy();
  });

  it('a bad route id renders not-found with no /api/learner/ request', async () => {
    const { urls } = await mount('/review/not-a-route', { '/api/me': () => json(200, me) });
    await screen.findByRole('heading', { name: /not found/i });
    expect(urls.filter((u) => u.startsWith('/api/learner/'))).toEqual([]);
  });

  it('a /#course-<id> URL lands on /lessons#course-<id>', async () => {
    // Green note 2026-12-08 (WEB-UI session_revision): the browser history starts at /#course-c1, so window.location shows the redirect.
    window.history.replaceState(null, '', '/#course-c1');
    const { AppRoot } = await load(() => import('./AppRoot'));
    const fetchFn = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      return url === '/api/me' ? json(200, me) : url === '/api/lessons' ? json(200, { lessons: [] }) : json(404, { error: 'not_found' });
    });
    // The forward is a history replace (WEB-UI FR-UI-3): the history length does not grow.
    const before = window.history.length;
    try {
      await act(async () => {
        render(<AppRoot fetch={fetchFn as unknown as typeof fetch} navigateAway={vi.fn()} />);
      });
      await waitFor(() => expect(window.location.pathname + window.location.hash).toBe('/lessons#course-c1'));
      expect(window.history.length).toBe(before);
    } finally {
      window.history.replaceState(null, '', '/');
    }
  });

  it('the not-found link targets /lessons', async () => {
    await mount('/no-such-page', { '/api/me': () => json(200, me) });
    expect(await screen.findByRole('link', { name: 'Back to lessons' })).toHaveProperty('pathname', '/lessons');
  });
});

describe('the home and the owner redirect (FR-UI-13, FR-UI-15)', () => {
  it('the home renders no step before the owner redirect decision', async () => {
    await mount('/', { '/api/me': () => json(200, me), '/api/lessons': () => json(200, { lessons: [] }), '/api/materials': () => json(200, { materials: [] }) });
    expect(screen.queryByRole('region', { name: /next step/i })).toBeNull();
  });

  it('/ makes no GET /api/compiles request', async () => {
    const { urls } = await mount('/', { '/api/me': () => json(200, me), '/api/lessons': () => json(200, { lessons: [] }) });
    expect(urls).not.toContain('/api/compiles');
  });
});

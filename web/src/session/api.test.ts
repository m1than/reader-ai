// @trace FR-SESSION-1
import { afterEach, describe, expect, it, vi } from 'vitest';
import * as api from './api';

// Red (V.web-session): the typed functions of web/src/session/api.ts over WEB-UI's API client.
// Green note 2026-12-08 (WEB-SESSION FR-SESSION-1): a bodiless call records init as undefined.
const sent: { url: string; init?: RequestInit | undefined }[] = [];
const respond = (body: unknown, status = 200) =>
  vi.fn(async (url: string, init?: RequestInit) => {
    sent.push({ url, init });
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  });

afterEach(() => {
  sent.length = 0;
  vi.unstubAllGlobals();
});

describe('session api (FR-SESSION-1)', () => {
  it('builds each path, query and body as listed', async () => {
    vi.stubGlobal('fetch', respond({ routes: [] }));
    await api.getRoutes('c1');
    expect(sent.at(-1)?.url).toBe('/api/learner/routes?course_id=c1');
    await api.getTracker('c1', 28);
    expect(sent.at(-1)?.url).toBe('/api/habit/tracker?course_id=c1&days=28');
    await api.postEntry({ id: 'e1', course_id: 'c1', session_id: 's1', interactions: 2, elapsed_ms: 900 });
    expect(sent.at(-1)?.init?.method).toBe('POST');
    expect(JSON.parse(String(sent.at(-1)?.init?.body))).toEqual({ id: 'e1', course_id: 'c1', session_id: 's1', interactions: 2, elapsed_ms: 900 });
  });

  it('passes a 401 to the sign-in navigation of WEB-UI', async () => {
    vi.stubGlobal('fetch', respond({ error: 'unauthenticated' }, 401));
    const signIn = vi.fn();
    api.setUnauthorizedHandler(signIn);
    await expect(api.getRoutes('c1')).rejects.toBeDefined();
    expect(signIn).toHaveBeenCalledTimes(1);
  });

  it('gives the habit 404 course_unknown as a typed error the module shows as the empty state', async () => {
    vi.stubGlobal('fetch', respond({ error: 'course_unknown' }, 404));
    await expect(api.getHabitPlan('nope')).rejects.toMatchObject({ status: 404, code: 'course_unknown' });
  });
});

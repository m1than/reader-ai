// @trace FR-SESSION-2
import { afterEach, describe, expect, it, vi } from 'vitest';
import { createLessonSessions, type Result } from './session';

// Red: createLessonSessions({ api, newId }) owns one view's lesson session (open, end, served list).
const LESSON = 'a1000000-0000-4000-8000-000000000001';
const SHA = 'a1'.repeat(32);
const openBody = (sessionId: string, served: unknown[] = []) => ({
  session_id: sessionId, session_kind: 'lesson', lesson_id: LESSON, revision_sha256: SHA,
  diagram_roles: {}, rules_version: 2, registry_version: 1, served,
});

afterEach(() => vi.restoreAllMocks());

describe('lesson sessions (FR-SESSION-2)', () => {
  it('stores the open body once and reuses it when the open is retried', async () => {
    const api = { openSession: vi.fn(async () => ({ status: 201, body: openBody('s1') })), endSession: vi.fn() };
    const sessions = createLessonSessions({ api, newId: () => 's1' });
    await sessions.open(LESSON);
    await sessions.open(LESSON);
    expect(api.openSession).toHaveBeenCalledTimes(1);
    expect(sessions.current()?.revision_sha256).toBe(SHA);
  });

  it('opens one new session when the open answers 409 session_ended', async () => {
    const ids = ['s1', 's2'];
    const api = {
      openSession: vi.fn()
        .mockResolvedValueOnce({ status: 409, body: { error: 'session_ended' } })
        .mockResolvedValueOnce({ status: 201, body: openBody('s2') }),
      endSession: vi.fn(),
    };
    const sessions = createLessonSessions({ api, newId: () => ids.shift()! });
    await sessions.open(LESSON);
    expect(api.openSession).toHaveBeenCalledTimes(2);
    expect(sessions.current()?.session_id).toBe('s2');
  });

  it('keeps no session for lesson_unknown', async () => {
    const api = { openSession: vi.fn(async () => ({ status: 404, body: { error: 'lesson_unknown' } })), endSession: vi.fn() };
    const sessions = createLessonSessions({ api, newId: () => 's3' });
    await sessions.open(LESSON);
    expect(sessions.current()).toBeNull();
  });

  it('keeps each served item with its serve id, lesson, revision, cell, item and served_as, in served order', async () => {
    const served = [
      { serve_id: 'v1', lesson_id: LESSON, revision_sha256: SHA, cell_id: 'c1', item_id: 'q1', served_as: 'recheck' },
      { serve_id: 'v2', lesson_id: LESSON, revision_sha256: SHA, cell_id: 'c2', item_id: 'q2', served_as: 'dispute' },
      { serve_id: 'v3', lesson_id: LESSON, revision_sha256: SHA, cell_id: 'c3', item_id: 'q3', served_as: 'review' },
    ];
    const api = {
      openSession: vi.fn(async ({ session_id }: { session_id: string }) => ({ status: 201, body: openBody(session_id, served) })),
      endSession: vi.fn(),
    };
    const sessions = createLessonSessions({ api, newId: () => 's11' });
    await sessions.open(LESSON);
    expect(sessions.current()?.served).toEqual(served);
    expect(sessions.current()?.served.map((s) => s.serve_id)).toEqual(['v1', 'v2', 'v3']);
  });

  it('gives every new mount a new session id, and leaving the view ends the session', async () => {
    const api = {
      openSession: vi.fn(async ({ session_id }: { session_id: string }) => ({ status: 201, body: openBody(session_id) })),
      endSession: vi.fn(async () => ({ status: 200, body: { session_id: 's4', ended: true } })),
    };
    const ids = ['s4', 's5'];
    const sessions = createLessonSessions({ api, newId: () => ids.shift()! });
    await sessions.open(LESSON);
    await sessions.leave();
    expect(api.endSession).toHaveBeenCalledWith('s4', { keepalive: true });
    await sessions.open(LESSON);
    expect(sessions.current()?.session_id).toBe('s5');
  });

  it('unmounting while the open is in flight ends the session once it opens (the StrictMode remount)', async () => {
    let resolveOpen: (value: Result) => void = () => undefined;
    const api = {
      openSession: vi.fn(() => new Promise<Result>((resolve) => (resolveOpen = resolve))),
      endSession: vi.fn(async () => ({ status: 200, body: {} })),
    };
    const sessions = createLessonSessions({ api, newId: () => 's6' });
    const opening = sessions.open(LESSON);
    const left = sessions.leave();
    expect(api.endSession).not.toHaveBeenCalled();
    resolveOpen({ status: 201, body: openBody('s6') });
    await Promise.all([opening, left]);
    expect(api.endSession).toHaveBeenCalledTimes(1);
    expect(api.endSession).toHaveBeenCalledWith('s6', { keepalive: true });
    expect(sessions.current()).toBeNull();
  });

  it('a view that opens again after leaving while an open is in flight gets a session of its own', async () => {
    let resolveFirst: (value: unknown) => void = () => undefined;
    const api = {
      openSession: vi
        .fn()
        .mockImplementationOnce(() => new Promise((resolve) => (resolveFirst = resolve)))
        .mockImplementationOnce(async ({ session_id }: { session_id: string }) => ({ status: 201, body: openBody(session_id) })),
      endSession: vi.fn(async () => ({ status: 200, body: {} })),
    };
    const ids = ['s8', 's9'];
    const sessions = createLessonSessions({ api, newId: () => ids.shift()! });
    const first = sessions.open(LESSON);
    const left = sessions.leave();
    const second = await sessions.open(LESSON);
    resolveFirst({ status: 201, body: openBody('s8') });
    await Promise.all([first, left]);
    expect(second?.session_id).toBe('s9');
    expect(sessions.current()?.session_id).toBe('s9');
    expect(api.endSession).toHaveBeenCalledWith('s8', { keepalive: true });
    expect(api.endSession).not.toHaveBeenCalledWith('s9', expect.anything());
  });

  it('end waits for an open in flight, and endUnless keeps a session on the same lesson', async () => {
    const api = {
      openSession: vi.fn(async ({ session_id }: { session_id: string }) => ({ status: 201, body: openBody(session_id) })),
      endSession: vi.fn(async () => ({ status: 200, body: {} })),
    };
    const sessions = createLessonSessions({ api, newId: () => 's10' });
    const opening = sessions.open(LESSON);
    await sessions.endUnless(LESSON);
    expect(api.endSession).not.toHaveBeenCalled();
    await opening;
    await sessions.endUnless('a1000000-0000-4000-8000-0000000000ff');
    expect(api.endSession).toHaveBeenCalledWith('s10');
    await sessions.end();
    expect(api.endSession).toHaveBeenCalledTimes(1);
  });
});

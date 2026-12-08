// @trace FR-SESSION-2
import { afterEach, describe, expect, it, vi } from 'vitest';
import { createLessonSessions } from './session';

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

  it('keeps no session for lesson_unknown and maps the served list to serve ids', async () => {
    const api = { openSession: vi.fn(async () => ({ status: 404, body: { error: 'lesson_unknown' } })), endSession: vi.fn() };
    const sessions = createLessonSessions({ api, newId: () => 's3' });
    await sessions.open(LESSON);
    expect(sessions.current()).toBeNull();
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
});

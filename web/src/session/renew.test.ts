// @trace FR-SESSION-3
// [unit] A post refused `session_ended` opens a new session for the view that held it; the posts after it go into the
// new one, with the same action id (WEB-SESSION code review round 3, finding 4).
import { describe, expect, it, vi } from 'vitest';
import type { LearnerEvent, PostResult, Poster } from './events';
import { withRenewal } from './renew';
import { createLessonSessions, renewSession } from './session';

const LESSON = 'a1000000-0000-4000-8000-000000000001';
const SHA = 'a1'.repeat(32);
const row = (serve_id: string) => ({ serve_id, lesson_id: LESSON, revision_sha256: SHA, cell_id: 'c1', item_id: 'q1', served_as: 'recheck' });
const body = (session_id: string, served: ReturnType<typeof row>[] = []) => ({
  session_id, session_kind: 'lesson', lesson_id: LESSON, revision_sha256: SHA, diagram_roles: {}, rules_version: 2, registry_version: 1, served,
});

const setup = (bodies: ReturnType<typeof body>[]) => {
  const ids = bodies.map((b) => b.session_id);
  const opened = [...bodies];
  const api = {
    openSession: vi.fn(async () => ({ status: 201, body: opened.shift() })),
    endSession: vi.fn(async () => ({ status: 200, body: {} })),
  };
  const onRenewed = vi.fn();
  const sessions = createLessonSessions({ api, newId: () => ids.shift()!, onRenewed });
  return { api, sessions, onRenewed };
};

const ended: PostResult = { status: 'refused', code: 'session_ended', text: 'ended' };
const inserted: PostResult = { status: 'inserted' };
const answer = (session_id: string, extra: Record<string, unknown> = {}): LearnerEvent => ({ kind: 'answer', id: 'act-1', session_id, cell_id: 'c1', item_id: 'q1', response: 'a', ...extra });

describe('a refused session_ended opens a new session (FR-SESSION-3)', () => {
  it('replaces the held session once, however many posts ask, and tells the view', async () => {
    const { api, sessions, onRenewed } = setup([body('s1'), body('s2')]);
    await sessions.open(LESSON);
    const [a, b] = await Promise.all([renewSession('s1'), renewSession('s1')]);
    expect(a?.session_id).toBe('s2');
    expect(b?.session_id).toBe('s2');
    expect(api.openSession).toHaveBeenCalledTimes(2);
    expect(sessions.current()?.session_id).toBe('s2');
    expect(onRenewed).toHaveBeenCalledTimes(1);
    await sessions.leave();
    expect(api.endSession).toHaveBeenCalledWith('s2', { keepalive: true });
  });

  it('renews nothing for a session no view holds, and nothing when the new open is refused', async () => {
    expect(await renewSession('nobody')).toBeNull();
    const api = {
      openSession: vi.fn().mockResolvedValueOnce({ status: 201, body: body('s3') }).mockResolvedValue({ status: 404, body: { error: 'lesson_unknown' } }),
      endSession: vi.fn(),
    };
    const sessions = createLessonSessions({ api, newId: () => 'id' });
    await sessions.open(LESSON);
    expect(await renewSession('s3')).toBeNull();
    expect(sessions.current()).toBeNull();
  });
});

describe('the poster after a session_ended refusal (FR-SESSION-3)', () => {
  it('sends the next post into the new session, with the same action id and the new session serve id', async () => {
    const sent: LearnerEvent[] = [];
    const results = [ended, inserted];
    const base: Poster = { post: async (e) => (sent.push(e), results.shift()!) };
    const renew = vi.fn(async () => body('s2', [row('v2')]));
    const poster = withRenewal(base, renew);
    expect((await poster.post(answer('s1', { serve_id: 'v1' }))).status).toBe('refused');
    expect(renew).toHaveBeenCalledWith('s1');
    expect((await poster.post(answer('s1', { serve_id: 'v1' }))).status).toBe('inserted');
    expect(sent[1]).toMatchObject({ id: 'act-1', session_id: 's2', serve_id: 'v2' });
    expect(sent[0]).toMatchObject({ session_id: 's1', serve_id: 'v1' });
  });

  it('drops a serve id the new session does not serve, and leaves other sessions alone', async () => {
    const sent: LearnerEvent[] = [];
    const results = [ended, inserted, inserted];
    const base: Poster = { post: async (e) => (sent.push(e), results.shift()!) };
    const poster = withRenewal(base, async () => body('s2'));
    await poster.post(answer('s1', { serve_id: 'v1' }));
    await poster.post(answer('s1', { serve_id: 'v1' }));
    await poster.post(answer('other', { serve_id: 'v9' }));
    expect(sent[1]?.serve_id).toBeUndefined();
    expect(sent[1]?.session_id).toBe('s2');
    expect(sent[2]).toMatchObject({ session_id: 'other', serve_id: 'v9' });
  });

  it('does not renew a renewed session again until a post is accepted into it', async () => {
    const results: PostResult[] = [ended, ended, inserted, ended];
    const base: Poster = { post: async () => results.shift()! };
    const renew = vi.fn(async (id: string) => body(id === 's1' ? 's2' : 's3'));
    const poster = withRenewal(base, renew);
    await poster.post(answer('s1')); // refused: s2 opens
    await poster.post(answer('s1')); // into s2, refused again: s2 is unproven, nothing opens
    expect(renew).toHaveBeenCalledTimes(1);
    await poster.post(answer('s1')); // into s2, accepted: s2 is proven
    await poster.post(answer('s1')); // into s2, refused: s2 ended after all, s3 opens
    expect(renew).toHaveBeenCalledTimes(2);
    expect(renew).toHaveBeenLastCalledWith('s2');
  });

  it('keeps the old session when nothing renews it', async () => {
    const sent: LearnerEvent[] = [];
    const base: Poster = { post: async (e) => (sent.push(e), ended) };
    const poster = withRenewal(base, async () => null);
    await poster.post(answer('s1'));
    await poster.post(answer('s1'));
    expect(sent.map((e) => e.session_id)).toEqual(['s1', 's1']);
  });
});

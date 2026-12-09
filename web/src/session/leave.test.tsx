// @trace FR-SESSION-2
// [unit] A page that is left ends the sessions its views hold on pagehide, after the queued posts; beforeunload alone ends
// nothing (the learner may stay on the page).
import { render } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { usePageHide, usePageHideLeave } from './leave';
import { createLessonSessions } from './session';

// The queue's flush, held by the case that has a post pending; the other cases see it settled.
const flush = vi.hoisted(() => ({ impl: (): Promise<void> => Promise.resolve() }));
vi.mock('./post', () => ({ flushPosts: () => flush.impl() }));

const body = { session_id: 's1', session_kind: 'lesson', lesson_id: 'l1', revision_sha256: null, diagram_roles: null, rules_version: 1, registry_version: 1, served: [] };

function Holder({ sessions }: { sessions: ReturnType<typeof createLessonSessions> }) {
  usePageHideLeave(sessions);
  return null;
}

const setup = async () => {
  const endSession = vi.fn(async () => ({ status: 200, body: {} }));
  const sessions = createLessonSessions({ api: { openSession: async () => ({ status: 201, body }), endSession }, newId: () => 'id' });
  await sessions.open('l1');
  const view = render(<Holder sessions={sessions} />);
  return { endSession, view };
};

describe('ending on pagehide (FR-SESSION-2)', () => {
  it('beforeunload alone ends nothing', async () => {
    const { endSession, view } = await setup();
    window.dispatchEvent(new Event('beforeunload', { cancelable: true }));
    await Promise.resolve();
    expect(endSession).not.toHaveBeenCalled();
    view.unmount();
  });

  it('pagehide sends the end with keepalive, once the posts are flushed', async () => {
    const { endSession, view } = await setup();
    window.dispatchEvent(new Event('pagehide'));
    await vi.waitFor(() => expect(endSession).toHaveBeenCalledTimes(1));
    expect(endSession).toHaveBeenCalledWith('s1', { keepalive: true });
    view.unmount();
  });

  it('a pending post holds the end until it has its result', async () => {
    let settle: () => void = () => undefined;
    flush.impl = () => new Promise<void>((resolve) => (settle = resolve));
    try {
      const { endSession, view } = await setup();
      window.dispatchEvent(new Event('pagehide'));
      await new Promise((r) => setTimeout(r, 20));
      expect(endSession).not.toHaveBeenCalled();
      settle();
      await vi.waitFor(() => expect(endSession).toHaveBeenCalledTimes(1));
      view.unmount();
    } finally {
      flush.impl = () => Promise.resolve();
    }
  });
});

describe('a page restored from the back-forward cache (FR-SESSION-3)', () => {
  function Restored({ restored }: { restored: () => void }) {
    usePageHide(() => undefined, restored);
    return null;
  }
  const show = (persisted: boolean) => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted }));

  it('loads again on pageshow with persisted, and not on a first load', () => {
    const restored = vi.fn();
    const view = render(<Restored restored={restored} />);
    show(false);
    expect(restored).not.toHaveBeenCalled();
    show(true);
    expect(restored).toHaveBeenCalledTimes(1);
    view.unmount();
    show(true);
    expect(restored).toHaveBeenCalledTimes(1);
  });
});

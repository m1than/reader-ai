// @trace FR-SESSION-14 NFR-SESSION-1 NFR-SESSION-2 INV-SESSION-5
import { describe, expect, it } from 'vitest';
import { createMeasure } from './measure';

// Red: the first-action window (FR-SESSION-14). Every test here is written; the ones that pin ADR-0010's thresholds
// are skipped with the reason "blocked: V.web-session-friction (ADR-0010 thresholds await the owner)".

describe('first-action measurement (FR-SESSION-14)', () => {
  // blocked: V.web-session-friction (ADR-0010 thresholds await the owner)
  it.skip('counts pointer clicks and counted key presses, not Shift, Control, Alt, Meta, Tab or typed characters (blocked: V.web-session-friction, ADR-0010 thresholds await the owner)', () => {
    const m = createMeasure({ now: () => 0, post: async () => undefined });
    m.key({ key: 'Shift', code: 'ShiftLeft' });
    m.key({ key: 'a', code: 'KeyA', inTextField: true });
    m.key({ key: 'Backspace', code: 'Backspace', inTextField: true });
    m.click();
    expect(m.snapshot().interactions).toBe(2);
  });

  // blocked: V.web-session-friction (ADR-0010 thresholds await the owner)
  it.skip('posts one entry per session, with the window started at page load and restarted by a navigation from the lesson list (blocked: V.web-session-friction, ADR-0010 thresholds await the owner)', async () => {
    const posts: { session_id: string; elapsed_ms: number }[] = [];
    let now = 1000;
    const m = createMeasure({ now: () => now, post: async (e) => { posts.push(e); } });
    now = 4000;
    m.navigate({ viaStepControl: false });
    m.studyAction({ session_id: 's1', course_id: 'c1' });
    m.studyAction({ session_id: 's1', course_id: 'c1' });
    expect(posts).toHaveLength(1);
    expect(posts[0]).toMatchObject({ session_id: 's1', elapsed_ms: 0 });
  });

  // blocked: V.web-session-friction (ADR-0010 thresholds await the owner)
  it.skip('continues the window through the resume navigation, and restarts it when the module ends a session and on visibilitychange to visible (blocked: V.web-session-friction, ADR-0010 thresholds await the owner)', () => {
    const m = createMeasure({ now: () => 500, post: async () => undefined });
    m.navigate({ viaStepControl: true });
    expect(m.snapshot().windowStart).toBe(0);
    m.endSession();
    expect(m.snapshot().windowStart).toBe(500);
  });

  // blocked: V.web-session-friction (ADR-0010 thresholds await the owner)
  it.skip('a visible idle tab keeps its window, and its late entry is posted with the long elapsed_ms (VEC-SESSION-2) (blocked: V.web-session-friction, ADR-0010 thresholds await the owner)', () => {
    let now = 0;
    const posts: { elapsed_ms: number }[] = [];
    const m = createMeasure({ now: () => now, post: async (e) => { posts.push(e); } });
    now = 2_400_000;
    m.studyAction({ session_id: 's1', course_id: 'c1' });
    expect(posts[0]!.elapsed_ms).toBe(2_400_000);
  });
});

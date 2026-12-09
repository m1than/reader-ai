// @trace FR-SESSION-14 NFR-SESSION-1 NFR-SESSION-2 INV-SESSION-5
import { describe, expect, it } from 'vitest';
import { createMeasure, ELAPSED_MS_MAX, INTERACTIONS_MAX } from './measure';

// The first-action window (FR-SESSION-14). ADR-0010's thresholds (<= 2 interactions, <= 10 s) were accepted by the owner
// on 2026-12-08; the cases below pin the window's rules, the browser spec pins the paths of VEC-SESSION-2.

describe('first-action measurement (FR-SESSION-14)', () => {
  it('counts pointer clicks and counted key presses, not Shift, Control, Alt, Meta, Tab or typed characters', () => {
    const m = createMeasure({ now: () => 0, post: async () => undefined });
    m.key({ key: 'Shift', code: 'ShiftLeft' });
    m.key({ key: 'a', code: 'KeyA', inTextField: true });
    m.key({ key: 'Backspace', code: 'Backspace', inTextField: true });
    m.click();
    expect(m.snapshot().interactions).toBe(2);
  });

  it('counts the commands of VEC-SESSION-2 `key_rules`, in a text field and outside it', () => {
    const m = createMeasure({ now: () => 0, post: async () => undefined });
    for (const key of ['Control', 'Alt', 'Meta', 'Tab']) m.key({ key, code: key });
    expect(m.snapshot().interactions).toBe(0);
    for (const key of ['Enter', ' ', 'Escape', 'ArrowDown', 'ArrowUp', 'Home', 'End', 'Backspace', 'Delete', 'a']) m.key({ key, code: key });
    expect(m.snapshot().interactions).toBe(10);
    // typed into a text field: Enter and Delete are commands, a letter, a digit and a space are content
    const field = createMeasure({ now: () => 0, post: async () => undefined });
    for (const key of ['3', 'a', ' ']) field.key({ key, code: key, inTextField: true });
    for (const key of ['Enter', 'Delete']) field.key({ key, code: key, inTextField: true });
    expect(field.snapshot().interactions).toBe(2);
  });

  it('posts one entry per session, with the window started at page load and restarted by a navigation from the lesson list', async () => {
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

  it('starts at page load: an action 1500 ms in, after 2 interactions, posts both', () => {
    const posts: unknown[] = [];
    let now = 0;
    const m = createMeasure({ now: () => now, post: async (e) => { posts.push(e); } });
    m.click();
    m.click();
    now = 1500;
    m.studyAction({ session_id: 's1', course_id: 'c1' });
    expect(posts).toEqual([{ session_id: 's1', course_id: 'c1', interactions: 2, elapsed_ms: 1500 }]);
  });

  it('continues the window through the resume navigation, and restarts it when the module ends a session and on visibilitychange to visible', () => {
    let now = 500;
    const m = createMeasure({ now: () => now, post: async () => undefined });
    m.navigate({ viaStepControl: true });
    expect(m.snapshot().windowStart).toBe(0);
    m.endSession();
    expect(m.snapshot().windowStart).toBe(500);
    m.click();
    now = 900;
    m.visible();
    expect(m.snapshot()).toEqual({ interactions: 0, windowStart: 900 });
  });

  it('an end caused by a step control restarts the window with the activation counted; any other end counts 0', () => {
    let now = 100;
    const m = createMeasure({ now: () => now, post: async () => undefined });
    m.click(); // the step control's activation
    m.stepControl(true);
    now = 120;
    m.endSession();
    expect(m.snapshot()).toEqual({ interactions: 1, windowStart: 120 });
    m.navigate({ viaStepControl: true }); // the navigation continues the window; the activation stays open
    now = 150;
    m.endSession(); // the home's unmount ends its session after the navigation: the activation still counts
    expect(m.snapshot()).toEqual({ interactions: 1, windowStart: 150 });
    m.stepControl(false);
    now = 200;
    m.endSession();
    expect(m.snapshot()).toEqual({ interactions: 0, windowStart: 200 });
  });

  it('only the first navigation after a step control is its own: a later navigation closes the activation, and a leave end then counts 0', () => {
    let now = 0;
    const m = createMeasure({ now: () => now, post: async () => undefined });
    m.click();
    m.stepControl(true);
    m.navigate({ viaStepControl: true });
    now = 50;
    m.navigate({ viaStepControl: false }); // Back
    now = 60;
    m.endSession(); // the lesson's leave end
    expect(m.snapshot()).toEqual({ interactions: 0, windowStart: 60 });
  });

  it('a second session 40 minutes later in the same page measures from its own window', () => {
    const posts: { session_id: string; interactions: number; elapsed_ms: number }[] = [];
    let now = 0;
    const m = createMeasure({ now: () => now, post: async (e) => { posts.push(e); } });
    m.click();
    now = 1000;
    m.studyAction({ session_id: 's1', course_id: 'c1' });
    now = 2_400_000;
    m.navigate({ viaStepControl: false });
    m.click();
    m.click();
    now = 2_401_200;
    m.studyAction({ session_id: 's2', course_id: 'c1' });
    expect(posts.map((p) => [p.session_id, p.interactions, p.elapsed_ms])).toEqual([['s1', 1, 1000], ['s2', 2, 1200]]);
  });

  it('a visible idle tab keeps its window, and its late entry is posted with the long elapsed_ms (VEC-SESSION-2)', () => {
    let now = 0;
    const posts: { elapsed_ms: number }[] = [];
    const m = createMeasure({ now: () => now, post: async (e) => { posts.push(e); } });
    now = 2_400_000;
    m.studyAction({ session_id: 's1', course_id: 'c1' });
    expect(posts[0]!.elapsed_ms).toBe(2_400_000);
  });

  it('VEC-SESSION-2 second-card-other-lesson and recall-then-resume give 2 each', () => {
    const posts: { session_id: string; interactions: number }[] = [];
    let now = 0;
    const m = createMeasure({ now: () => now, post: async (e) => { posts.push(e); } });
    // second-card-other-lesson: Show answer, Good; the home ends the first card's session; Show answer, Good
    m.click();
    m.click();
    m.studyAction({ session_id: 'a2', course_id: 'c1' });
    now = 3000;
    m.endSession();
    m.click();
    m.click();
    m.studyAction({ session_id: 'a1', course_id: 'c1' });
    // recall-then-resume: the home ends the card's session as its step moves to the resume; Resume (a step control), Run
    now = 6000;
    m.endSession();
    m.click();
    m.stepControl(true);
    m.navigate({ viaStepControl: true });
    m.click();
    m.studyAction({ session_id: 'lab', course_id: 'c1' });
    expect(posts.map((p) => [p.session_id, p.interactions])).toEqual([['a2', 2], ['a1', 2], ['lab', 2]]);
  });

  it('takes the count and the window of an action from its mark, not from a later restart', () => {
    const posts: { interactions: number; elapsed_ms: number }[] = [];
    let now = 0;
    const m = createMeasure({ now: () => now, post: async (e) => { posts.push(e); } });
    m.click();
    now = 700;
    const mark = m.mark();
    now = 800;
    m.endSession();
    m.studyAction({ session_id: 's1', course_id: 'c1' }, mark);
    expect(posts).toEqual([expect.objectContaining({ interactions: 1, elapsed_ms: 700 })]);
  });

  it('does not post an entry above SRV-HABIT bounds.interactions_max or bounds.elapsed_ms_max, and still counts the session as done', () => {
    const posts: unknown[] = [];
    let now = 0;
    const m = createMeasure({ now: () => now, post: async (e) => { posts.push(e); } });
    now = ELAPSED_MS_MAX + 1;
    m.studyAction({ session_id: 's1', course_id: 'c1' });
    now = 10;
    m.navigate({ viaStepControl: false });
    for (let i = 0; i <= INTERACTIONS_MAX; i += 1) m.click();
    m.studyAction({ session_id: 's2', course_id: 'c1' });
    expect(posts).toEqual([]);
    now = 20;
    m.studyAction({ session_id: 's1', course_id: 'c1' });
    expect(posts).toEqual([]);
    expect(ELAPSED_MS_MAX).toBe(3_600_000);
    expect(INTERACTIONS_MAX).toBe(1000);
  });
});

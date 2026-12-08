// @trace FR-GOAL-27 FR-GOAL-29 FR-GOAL-30 VEC-GOAL-9
// The goal page through the app (AppRoot at /courses/<id>/goal) over a fake fetch answering VEC-GOAL-9: each state,
// the consent switches, withdraw, delete, the re-ask card, the lessons and the export.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { load } from '../app/testing/load';
import { body, goalFixture, goalServer, refusal, type Override } from './testkit';

const fx = goalFixture();
const C = fx.ids.course;
const L = fx.ids.lessons;

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const page = (name: string, extra: Record<string, unknown> = {}) => ({ status: 200, body: { ...body(name), ...extra } });

const mount = async (overrides: Record<string, Override> = {}, course = C) => {
  const { AppRoot } = await load(() => import('../app/AppRoot'));
  expect(AppRoot).toBeTypeOf('function');
  const server = goalServer({ overrides });
  await act(async () => {
    render(<AppRoot initialPath={`/courses/${course}/goal`} fetch={server.fetch} navigateAway={vi.fn()} />);
  });
  await screen.findByRole('heading', { level: 1, name: 'Your goal' });
  return server;
};
const click = async (el: HTMLElement) => {
  await act(async () => {
    fireEvent.click(el);
  });
};
const goalPath = `/api/goal?course_id=${C}&language=en`;

describe('the goal page (FR-GOAL-27)', () => {
  it('shows a current goal: statement, fields, uses, chips, lessons by title, versions', async () => {
    await mount();
    expect(await screen.findByText((body('page.with_goal').current as { statement: string }).statement)).toBeTruthy();
    const terms = [...document.querySelectorAll('dt')].map((d) => d.textContent);
    expect(terms).toEqual(expect.arrayContaining(['What you will be able to do', 'Why it matters', 'How you will know', 'What may get in the way', 'If that happens', 'Where', 'How', 'Kind of goal', 'Your level', 'Focus lessons', 'Not needed']));
    expect(terms).not.toContain('What you have done before');
    expect(screen.getByText('Apply it at work')).toBeTruthy();
    expect(screen.getByText('Some experience')).toBeTruthy();
    const versions = screen.getByRole('heading', { level: 2, name: 'Versions' }).closest('section')!;
    const rows = within(versions).getAllByRole('listitem').map((li) => li.textContent);
    expect(rows[0]).toMatch(/^Version 2 · Approved · Interview · /);
    expect(rows[1]).toMatch(/^Version 1 · Withdrawn · Edit · /);
  });

  it('shows the minimal goal with null fields and the dropped id', async () => {
    await mount({ [`GET ${goalPath}`]: page('page_minimal_goal') });
    await screen.findByText((body('page.with_goal').current as { statement: string }).statement);
    const terms = [...document.querySelectorAll('dt')].map((d) => d.textContent);
    expect(terms).not.toContain('What you will be able to do');
    expect(terms).not.toContain('Kind of goal');
  });

  it('shows each flag as a note stating the picks only', async () => {
    await mount({ [`GET ${goalPath}`]: page('page.with_goal', { flags: fx.page.flags_on }) });
    expect(await screen.findByText('No focus lesson is marked; the whole course counts the same.')).toBeTruthy();
    expect(screen.getByText('Most lessons are marked “not needed”.')).toBeTruthy();
    expect(screen.getByText('Some focus lessons are gone after a re-plan. Pick them again in Edit.')).toBeTruthy();
  });

  it('posts an edit with the whole content and the changed flag when a consent switch changes', async () => {
    const server = await mount();
    const tutor = await screen.findByRole('switch', { name: 'Send my goal to the tutor' });
    const texts = (body('page.with_goal').texts as { consent: Record<string, string> }).consent;
    expect(document.getElementById(tutor.getAttribute('aria-describedby') ?? '')?.textContent).toBe(texts.tutor);
    await click(tutor);
    const cur = body('page.with_goal').current as Record<string, unknown>;
    expect(server.writes().filter((w) => w.path === '/api/goal/versions')).toEqual([
      {
        method: 'POST',
        path: '/api/goal/versions',
        body: {
          course_id: C,
          base_version: 2,
          action: 'edit',
          fields: {
            statement: cur.statement, outcome: cur.outcome, why: cur.why, evidence: cur.evidence, experience: cur.experience,
            obstacle: cur.obstacle, if_then: cur.if_then, use_contexts: cur.use_contexts, goal_kind: cur.goal_kind,
            self_level: cur.self_level, focus_lessons: cur.focus_lessons, skip_lessons: cur.skip_lessons,
            consent: { tutor: true, compile: false },
          },
        },
      },
    ]);
    await waitFor(() => expect(server.log.filter((r) => r.path === goalPath).length).toBe(2));
  });

  it('withdraws after a dialog showing the server notice', async () => {
    const server = await mount();
    await click(await screen.findByRole('button', { name: 'Withdraw…' }));
    const dialog = await screen.findByRole('dialog', { name: 'Withdraw your goal?' });
    expect(within(dialog).getByText((body('page.with_goal').texts as { notices: { withdraw: string } }).notices.withdraw)).toBeTruthy();
    await click(within(dialog).getByRole('button', { name: 'Withdraw' }));
    expect(server.writes().filter((w) => w.path === '/api/goal/versions').map((w) => w.body)).toEqual([{ course_id: C, base_version: 2, action: 'withdraw' }]);
  });

  it('opens the editor on Edit and posts its body; re-reads on version_stale', async () => {
    const server = await mount({ 'POST /api/goal/versions': refusal('version_stale') });
    await click(await screen.findByRole('button', { name: 'Edit' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Your goal in one or two sentences' }), { target: { value: 'Edited' } });
    await click(screen.getByRole('button', { name: 'Save' }));
    expect(server.writes().at(-1)!.body).toMatchObject({ course_id: C, base_version: 2, action: 'edit', fields: { statement: 'Edited' } });
    expect(await screen.findByText('Your goal changed in another tab; this is the current one.')).toBeTruthy();
    await waitFor(() => expect(server.log.filter((r) => r.path === goalPath).length).toBe(2));
    // The stale form closes, so it cannot be saved over the version another tab wrote.
    expect(screen.queryByRole('textbox', { name: 'Your goal in one or two sentences' })).toBeNull();
    expect(screen.getByText((body('page.with_goal').current as { statement: string }).statement)).toBeTruthy();
  });

  it('offers the intake without a goal; resumes with an open draft; both with a goal and a draft', async () => {
    let server = await mount({}, fx.ids.course_no_goal);
    expect(await screen.findByText('No goal for this course yet.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Set your goal' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Delete…' })).toBeNull();
    expect(server.writes()).toEqual([]);
    cleanup();
    server = await mount({}, fx.ids.course_draft);
    expect(await screen.findByRole('button', { name: 'Continue your goal' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Delete…' })).toBeTruthy();
    cleanup();
    await mount({ [`GET ${goalPath}`]: page('page_goal_and_draft') });
    expect(await screen.findByText('An interview for a new version is open.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Continue your goal' })).toBeTruthy();
  });

  it('offers Delete… with version rows only', async () => {
    await mount({ [`GET /api/goal?course_id=${fx.ids.course_no_goal}&language=en`]: page('page.without_goal', { versions: (body('page.with_goal').versions as unknown[]).slice(1) }) }, fx.ids.course_no_goal);
    expect(await screen.findByRole('button', { name: 'Delete…' })).toBeTruthy();
  });

  it('posts one re-ask per load with a goal, none without; each answer; adjust and drop_part open the editor', async () => {
    let server = await mount({ 'POST /api/goal/reasks': { status: 200, body: fx.reask.open } });
    const statement = (fx.reask.open!.reask as { statement: string }).statement;
    const card = await screen.findByText(`Is your goal still this: «${statement}»?`);
    expect(server.writes().filter((w) => w.path === '/api/goal/reasks')).toEqual([{ method: 'POST', path: '/api/goal/reasks', body: { course_id: C } }]);
    await click(screen.getByRole('button', { name: 'Yes' }));
    expect(server.writes().at(-1)).toEqual({ method: 'POST', path: `/api/goal/reasks/${fx.ids.reask}`, body: { answer: 'yes' } });
    await waitFor(() => expect(card.isConnected).toBe(false));
    for (const answer of ['Adjust', 'Drop part']) {
      cleanup();
      server = await mount({ 'POST /api/goal/reasks': { status: 200, body: fx.reask.open } });
      await click(await screen.findByRole('button', { name: answer }));
      expect(server.writes().at(-1)!.body).toEqual({ answer: answer === 'Adjust' ? 'adjust' : 'drop_part' });
      expect(await screen.findByRole('textbox', { name: 'Your goal in one or two sentences' })).toBeTruthy();
    }
    cleanup();
    server = await mount({}, fx.ids.course_no_goal);
    await screen.findByText('No goal for this course yet.');
    expect(server.writes()).toEqual([]);
  });

  it('asks plainly when the re-ask has no statement, and notes refocus', async () => {
    await mount({ 'POST /api/goal/reasks': { status: 200, body: fx.reask.open_withdrawn } });
    expect(await screen.findByText('Is your goal still the same?')).toBeTruthy();
    cleanup();
    await mount({ 'POST /api/goal/reasks': { status: 200, body: fx.reask.open_refocus } });
    expect(await screen.findByText('Some focus lessons are gone; pick them again in Edit.')).toBeTruthy();
  });

  it('shows not-found and errors', async () => {
    await mount({}, 'aaaaaaaa-0000-4000-8000-000000000000');
    expect(await screen.findByText('This course does not exist or was deleted.')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Back to the lessons' }).getAttribute('href')).toBe('/lessons');
    cleanup();
    await mount({ [`GET ${goalPath}`]: { status: 503, body: { error: 'unavailable' } } });
    expect(await screen.findByText('Something went wrong. Try again.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
  });
});

describe('lessons, the offer and export (FR-GOAL-29)', () => {
  it('names lessons by title, a missing id as gone, and offers deletion only under a not-done “not needed” lesson', async () => {
    await mount({ [`GET ${goalPath}`]: page('page.with_goal', { current: { ...(body('page.with_goal').current as object), focus_lessons: [L[0], 'ffffffff-0000-4000-8000-000000000000'] } }) });
    const lessons = (await screen.findByRole('heading', { level: 2, name: 'Lessons' })).closest('section')!;
    const rows = within(lessons).getAllByRole('listitem');
    expect(rows.map((r) => r.textContent)).toEqual([
      expect.stringContaining('Synthetic lesson 1'),
      expect.stringContaining('Synthetic lesson 2'),
      expect.stringContaining('Synthetic lesson 3'),
    ]);
    expect(within(rows[0]!).getByText('Focus')).toBeTruthy();
    expect(within(rows[2]!).getByText('Not needed')).toBeTruthy();
    expect(within(rows[2]!).getByText('If you have not started it, you can delete it with Delete… in its menu in the lesson list.')).toBeTruthy();
    expect(within(rows[2]!).getByRole('link', { name: 'Open the lesson list' }).getAttribute('href')).toBe(`/#course-${C}`);
    expect(screen.getAllByText('If you have not started it, you can delete it with Delete… in its menu in the lesson list.')).toHaveLength(1);
    expect(screen.getByText(/a lesson that is gone/)).toBeTruthy();
  });

  it('downloads goal-<course>.json with the course, current goal and versions, without a request', async () => {
    const created: Blob[] = [];
    const createObjectURL = vi.fn((b: Blob) => (created.push(b), 'blob:goal'));
    const revokeObjectURL = vi.fn();
    Object.assign(URL, { createObjectURL, revokeObjectURL });
    const clicked: Array<{ href: string; download: string }> = [];
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push({ href: this.href, download: this.download });
    });
    const server = await mount();
    expect(await screen.findByText('This file holds your current goal and the list of versions.')).toBeTruthy();
    await waitFor(() => expect(server.to('/api/goal/reasks')).toHaveLength(1));
    const before = server.log.length;
    await click(screen.getByRole('button', { name: 'Download (JSON)' }));
    expect(clicked).toEqual([{ href: 'blob:goal', download: `goal-${C}.json` }]);
    const text = await created[0]!.text();
    const pg = body('page.with_goal');
    expect(JSON.parse(text)).toEqual({ course_id: C, current: pg.current, versions: pg.versions });
    expect(created[0]!.type).toMatch(/^application\/json/);
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:goal');
    expect(server.log.length).toBe(before);
  });
});

describe('delete (FR-GOAL-30)', () => {
  it('needs the handle typed, shows both notices, sends confirm, and maps each answer', async () => {
    const server = await mount();
    await click(await screen.findByRole('button', { name: 'Delete…' }));
    const dialog = await screen.findByRole('dialog', { name: 'Delete your goal for this course?' });
    const notices = (body('page.with_goal').texts as { notices: Record<string, string> }).notices;
    const paragraphs = within(dialog).getAllByText((_, el) => el?.tagName === 'P' && [notices.delete, notices.withdraw].includes(el.textContent ?? ''));
    expect(paragraphs.map((p) => p.textContent)).toEqual([notices.delete, notices.withdraw]);
    expect(document.activeElement).toBe(within(dialog).getByRole('button', { name: 'Cancel' }));
    const confirm = within(dialog).getByRole('button', { name: 'Delete' });
    expect((confirm as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(within(dialog).getByRole('textbox', { name: 'Type ivan to confirm' }), { target: { value: ' ivan ' } });
    expect((confirm as HTMLButtonElement).disabled).toBe(false);
    await click(confirm);
    expect(server.writes().at(-1)).toEqual({ method: 'DELETE', path: `/api/goal?course_id=${C}`, body: { confirm: 'ivan' } });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('shows confirm_mismatch and reauth_required with its sign-in link', async () => {
    await mount({ [`DELETE /api/goal?course_id=${C}`]: refusal('confirm_mismatch') });
    await click(await screen.findByRole('button', { name: 'Delete…' }));
    let dialog = await screen.findByRole('dialog');
    fireEvent.change(within(dialog).getByRole('textbox'), { target: { value: 'ivan' } });
    await click(within(dialog).getByRole('button', { name: 'Delete' }));
    expect(await within(dialog).findByText('That is not your handle.')).toBeTruthy();
    cleanup();
    await mount({ [`DELETE /api/goal?course_id=${C}`]: refusal('reauth_required') });
    await click(await screen.findByRole('button', { name: 'Delete…' }));
    dialog = await screen.findByRole('dialog');
    fireEvent.change(within(dialog).getByRole('textbox'), { target: { value: 'ivan' } });
    await click(within(dialog).getByRole('button', { name: 'Delete' }));
    expect(await within(dialog).findByText('Sign in again to do this (required every 10 minutes for account actions).')).toBeTruthy();
    expect(within(dialog).getByRole('link', { name: 'Sign in again' }).getAttribute('href')).toBe('/api/auth/signin?next=/settings');
  });
});

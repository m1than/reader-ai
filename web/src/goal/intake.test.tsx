// @trace FR-GOAL-26 VEC-GOAL-9
// The intake panel over a fake fetch answering VEC-GOAL-9: start bodies, the frame and consent, each phase's
// controls, client-side answer checks, the pending poll, Q6's boxes, Q8, redo, errors and focus.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ComponentProps } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { load } from '../app/testing/load';
import { body, goalFixture, goalServer, refusal, type GoalServer, type Override } from './testkit';

type Panel = typeof import('./IntakePanel');
type ApiMod = typeof import('./api');

const fx = goalFixture();
const C = fx.ids.course;
const I = fx.ids.intake;

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const viewAs = (name: string, extra: Record<string, unknown> = {}) => ({ status: 200, body: { ...body(name), ...extra } });
const startAs = (name: string) => ({ status: 201, body: { ...body(name), frame: fx.views.start!.frame, consent_texts: fx.views.start!.consent_texts } });

const mount = async (
  props: Partial<ComponentProps<Panel['IntakePanel']>> = {},
  opts: { overrides?: Record<string, Override>; server?: GoalServer } = {},
) => {
  const { IntakePanel } = await load<Panel>(() => import('./IntakePanel'));
  const { createGoalApi } = await load<ApiMod>(() => import('./api'));
  expect(IntakePanel).toBeTypeOf('function');
  const server = opts.server ?? goalServer({ overrides: opts.overrides });
  const api = createGoalApi({ fetch: server.fetch, onUnauthorized: vi.fn() });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const all = { api, goalKey: { material_id: 'up-1', course_title: 'Synthetic book' }, language: 'en' as const, ...props };
  const view = render(
    <QueryClientProvider client={client}>
      <IntakePanel {...all} />
    </QueryClientProvider>,
  );
  const rerender = (next: Partial<ComponentProps<Panel['IntakePanel']>>) =>
    view.rerender(
      <QueryClientProvider client={client}>
        <IntakePanel {...all} {...next} />
      </QueryClientProvider>,
    );
  return { server, rerender };
};

const press = async (name: string | RegExp) => {
  await act(async () => {
    fireEvent.click(await screen.findByRole('button', { name }));
  });
};
const start = () => press('Set your goal');
const answerBox = () => screen.getByRole('textbox') as HTMLTextAreaElement;
const type = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });

describe('the intake panel: start (FR-GOAL-26 Q0)', () => {
  it('sends nothing before the press, then a material start with consent off', async () => {
    const { server } = await mount();
    expect(screen.getByRole('heading', { level: 2, name: 'Your goal' })).toBeTruthy();
    expect(screen.getByText('About 3–5 minutes. Your answers steer the plan, the tutor’s questions and the examples.')).toBeTruthy();
    expect(server.log).toEqual([]);
    await start();
    expect(server.writes()).toEqual([
      { method: 'POST', path: '/api/goal/intakes', body: { material_id: 'up-1', course_title: 'Synthetic book', language: 'en', consent_intake: false } },
    ]);
  });

  it('starts a course key after attaching with its own material, without reading the course list', async () => {
    const { server } = await mount({ goalKey: { material_id: 'up-1', course_title: 'Synthetic book', course_id: C } });
    await start();
    expect(server.writes().map((r) => [r.path, r.body])).toEqual([
      ['/api/goal/attach', { material_id: 'up-1', course_id: C }],
      ['/api/goal/intakes', { course_id: C, course_title: '', language: 'en', consent_intake: false }],
    ]);
    expect(server.to('/api/courses')).toEqual([]);
  });

  it('starts a bare course key after reading its material and attaching; no attach without a material', async () => {
    let r = await mount({ goalKey: { course_id: C } });
    await start();
    expect(r.server.log.map((x) => `${x.method} ${x.path}`)).toEqual(['GET /api/courses', 'POST /api/goal/attach', 'POST /api/goal/intakes']);
    expect(r.server.writes()[0]!.body).toEqual({ material_id: fx.ids.material, course_id: C });
    cleanup();
    r = await mount({ goalKey: { course_id: 'c-none' } }, { overrides: { 'GET /api/courses': { status: 200, body: { courses: [] } } } });
    await start();
    expect(r.server.writes().map((x) => x.path)).toEqual(['/api/goal/intakes']);
  });

  it('ignores attach’s draft_exists and starts; stops on another attach failure', async () => {
    let r = await mount({ goalKey: { course_id: C, material_id: 'up-1', course_title: 'x' } }, { overrides: { 'POST /api/goal/attach': refusal('draft_exists') } });
    await start();
    expect(r.server.writes().map((x) => x.path)).toEqual(['/api/goal/attach', '/api/goal/intakes']);
    cleanup();
    r = await mount({ goalKey: { course_id: C, material_id: 'up-1', course_title: 'x' } }, { overrides: { 'POST /api/goal/attach': { status: 503, body: { error: 'unavailable' } } } });
    await start();
    expect(r.server.writes().map((x) => x.path)).toEqual(['/api/goal/attach']);
    expect(await screen.findByText('Something went wrong. Try again.')).toBeTruthy();
  });

  it('reads “Continue your goal” when resumable', async () => {
    await mount({ resumable: true });
    expect(await screen.findByRole('button', { name: 'Continue your goal' })).toBeTruthy();
  });

  it('shows the frame and the intake consent with its server description; the toggle posts consent', async () => {
    const { server } = await mount();
    await start();
    expect(await screen.findByText(fx.views.start!.frame as string)).toBeTruthy();
    const box = screen.getByRole('checkbox', { name: 'Let the model ask follow-up questions' }) as HTMLInputElement;
    expect(box.checked).toBe(false);
    const described = document.getElementById(box.getAttribute('aria-describedby') ?? '');
    expect(described?.textContent).toBe((fx.views.start!.consent_texts as Record<string, string>).intake);
    expect(screen.queryByRole('checkbox', { name: /tutor/i })).toBeNull();
    await act(async () => {
      fireEvent.click(box);
    });
    expect(server.writes().at(-1)).toEqual({ method: 'POST', path: `/api/goal/intakes/${I}/consent`, body: { intake: true } });
  });

  it('calls onStarted once the intake answers', async () => {
    const onStarted = vi.fn();
    await mount({ onStarted });
    await start();
    await waitFor(() => expect(onStarted).toHaveBeenCalledTimes(1));
  });
});

describe('the intake panel: steps (FR-GOAL-26 a-g)', () => {
  it('asks Q1 with its text as the answer box label, no Skip, Done for now, and answers with the view’s step', async () => {
    const { server } = await mount();
    await start();
    const box = await screen.findByRole('textbox', { name: fx.views.start!.text as string });
    expect(screen.queryByRole('button', { name: 'Skip' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Done for now' })).toBeTruthy();
    type(box, '  Run the service calmly  ');
    await press('Answer');
    expect(server.writes().at(-1)).toEqual({ method: 'POST', path: `/api/goal/intakes/${I}/steps`, body: { step: 1, answer: 'Run the service calmly' } });
    expect(await screen.findByText('Follow-up question')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Skip' })).toBeTruthy();
  });

  it('refuses an empty or 501-code-point answer in the client', async () => {
    const { server } = await mount();
    await start();
    await screen.findByRole('textbox');
    const before = server.log.length;
    type(answerBox(), '   ');
    await press('Answer');
    const error = await screen.findByText('Write an answer of 1 to 500 characters.');
    expect(answerBox().getAttribute('aria-describedby')).toContain(error.id);
    type(answerBox(), '😀'.repeat(501));
    await press('Answer');
    expect(server.log.length).toBe(before);
    type(answerBox(), '😀'.repeat(500));
    await press('Answer');
    expect(server.log.length).toBe(before + 1);
  });

  it('marks a model probe and offers chips only at the question, from the view’s values, with Not set', async () => {
    await mount({}, { overrides: { 'POST /api/goal/intakes': startAs('q1_probe_model') } });
    await start();
    expect(await screen.findByText('Follow-up question from the model')).toBeTruthy();
    cleanup();
    const { server } = await mount({}, { overrides: { 'POST /api/goal/intakes': startAs('q2_ask') } });
    await start();
    const group = await screen.findByRole('radiogroup', { name: 'What kind of goal is it?' });
    const radios = within(group).getAllByRole('radio') as HTMLInputElement[];
    expect(radios.map((r) => r.closest('label')?.textContent ?? r.getAttribute('aria-label'))).toEqual([
      'Not set', 'Apply it at work', 'My own project', 'An exam', 'A career change', 'Teach others', 'Curiosity', 'Something else',
    ]);
    expect(radios[0]!.checked).toBe(true);
    type(answerBox(), 'On call');
    await press('Answer');
    expect(server.writes().at(-1)!.body).toEqual({ step: 3, answer: 'On call' });
    cleanup();
    const s2 = await mount({}, { overrides: { 'POST /api/goal/intakes': startAs('q2_ask') } });
    await start();
    await act(async () => {
      fireEvent.click(screen.getByRole('radio', { name: 'An exam' }));
    });
    type(answerBox(), 'On call');
    await press('Answer');
    expect(s2.server.writes().at(-1)!.body).toEqual({ step: 3, answer: 'On call', goal_kind: 'exam' });
  });

  it('sends a chosen level with a skip at Q4, and shows no chips on a probe', async () => {
    const { server } = await mount({}, { overrides: { 'POST /api/goal/intakes': startAs('q4_ask') } });
    await start();
    await act(async () => {
      fireEvent.click(await screen.findByRole('radio', { name: 'Some experience' }));
    });
    await press('Skip');
    expect(server.writes().at(-1)!.body).toEqual({ step: 4, skip: true, self_level: 'some' });
    cleanup();
    await mount({}, { overrides: { 'POST /api/goal/intakes': { status: 201, body: { ...startAs('q4_ask').body, probe: 1, text: 'What was the hardest part of that?' } } } });
    await start();
    await screen.findByText('Follow-up question');
    expect(screen.queryByRole('radiogroup')).toBeNull();
  });

  it('keeps the typed answer when the request fails', async () => {
    await mount({}, { overrides: { [`POST /api/goal/intakes/${I}/steps`]: { status: 503, body: { error: 'unavailable' } } } });
    await start();
    type(await screen.findByRole('textbox'), 'kept text');
    await press('Answer');
    expect(await screen.findByText('Something went wrong. Try again.')).toBeTruthy();
    expect(answerBox().value).toBe('kept text');
  });

  it('polls a pending intake every second until the phase changes, and stops on unmount', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let reads = 0;
    const { server } = await mount({}, {
      overrides: {
        'POST /api/goal/intakes': startAs('pending'),
        [`GET /api/goal/intakes/${I}`]: () => {
          reads += 1;
          return reads < 3 ? viewAs('pending') : viewAs('q1_probe_model');
        },
      },
    });
    await start();
    expect(await screen.findByRole('status')).toHaveProperty('textContent', 'Thinking of a follow-up question…');
    expect(screen.getByRole('button', { name: 'Done for now' })).toBeTruthy();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(reads).toBe(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(reads).toBe(3);
    await screen.findByText('Follow-up question from the model');
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(reads).toBe(3);
    expect(server.writes().length).toBe(1);
    cleanup();
    reads = 0;
    await mount({}, { overrides: { 'POST /api/goal/intakes': startAs('summary_pending'), [`GET /api/goal/intakes/${I}`]: () => ((reads += 1), viewAs('summary_pending')) } });
    await start();
    expect(await screen.findByText('Drafting your goal statement…')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Done for now' })).toBeNull();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(reads).toBeGreaterThanOrEqual(1);
    cleanup();
    const after = reads;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(reads).toBe(after);
  });

  it('keeps a half-typed answer, the chip and focus when the consent toggle bumps the step', async () => {
    const { server } = await mount({}, { server: goalServer({ start: 'q2_ask' }) });
    await start();
    fireEvent.click(await screen.findByRole('radio', { name: 'An exam' }));
    type(answerBox(), 'half typed');
    const box = screen.getByRole('checkbox', { name: 'Let the model ask follow-up questions' });
    box.focus();
    await act(async () => {
      fireEvent.click(box);
    });
    expect(server.writes().at(-1)!.path).toBe(`/api/goal/intakes/${I}/consent`);
    await waitFor(() => expect((box as HTMLInputElement).checked).toBe(true));
    expect(answerBox().value).toBe('half typed');
    expect((screen.getByRole('radio', { name: 'An exam' }) as HTMLInputElement).checked).toBe(true);
    expect(document.activeElement).toBe(box);
  });

  it('points Q5 to the plan form on /import, and to the course menu for a course key; Continue posts form', async () => {
    const { server } = await mount({}, { overrides: { 'POST /api/goal/intakes': startAs('form') } });
    await start();
    expect(await screen.findByText('Next: your study time.')).toBeTruthy();
    expect(screen.getByText('Set it with “Plan study time” for this source; then continue here.')).toBeTruthy();
    await press('Continue');
    expect(server.writes().at(-1)!.body).toEqual({ step: 5, form: true });
    cleanup();
    await mount({ goalKey: { course_id: C } }, { overrides: { 'POST /api/goal/intakes': startAs('form') } });
    await start();
    expect(await screen.findByText('This course already has its study plan; change it with “Change dates and pace” in the course menu.')).toBeTruthy();
  });

  it('waits for the course at Q6 before it exists', async () => {
    await mount({}, { overrides: { 'POST /api/goal/intakes': startAs('wait_course') } });
    await start();
    expect(await screen.findByText('The choice of lessons comes once the course is created.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Done for now' })).toBeTruthy();
  });

  it('picks lessons at Q6: exclusive boxes per row, at most five focus, the lists in lesson order', async () => {
    const many = { ...startAs('q6_ask').body, lessons: Array.from({ length: 7 }, (_, i) => ({ id: `00000000-0000-4000-8000-00000000000${i}`, ordinal: i + 1, title: `Synthetic lesson ${i + 1}` })) };
    const { server } = await mount({ goalKey: { course_id: C } }, { overrides: { 'POST /api/goal/intakes': { status: 201, body: many } } });
    await start();
    const legend = await screen.findByText(fx.views.q6_ask!.text as string);
    expect(legend.tagName).toBe('LEGEND');
    const focus = () => screen.getAllByRole('checkbox', { name: /^Focus/ }) as HTMLInputElement[];
    const skip = () => screen.getAllByRole('checkbox', { name: /^Not needed/ }) as HTMLInputElement[];
    expect(screen.getByText('1. Synthetic lesson 1')).toBeTruthy();
    fireEvent.click(skip()[0]!);
    fireEvent.click(focus()[0]!);
    expect(skip()[0]!.checked).toBe(false);
    for (const i of [1, 2, 3, 4]) fireEvent.click(focus()[i]!);
    expect(screen.getByText('Up to 5 focus lessons.')).toBeTruthy();
    expect(focus()[5]!.disabled).toBe(true);
    fireEvent.click(skip()[6]!);
    fireEvent.click(skip()[5]!);
    await press('Save the choice');
    const ids = many.lessons.map((l) => l.id);
    expect(server.writes().at(-1)!.body).toEqual({ step: 6, focus_lessons: ids.slice(0, 5), skip_lessons: [ids[5], ids[6]] });
  });

  it('skips Q6', async () => {
    const { server } = await mount({ goalKey: { course_id: C } }, { overrides: { 'POST /api/goal/intakes': startAs('q6_ask') } });
    await start();
    await press('Skip');
    expect(server.writes().at(-1)!.body).toEqual({ step: 6, skip: true });
  });

  it('approves at Q8 with every phrasing field, the chips and the consent flags, no lesson key', async () => {
    const { server } = await mount({ goalKey: { course_id: C } }, { overrides: { 'POST /api/goal/intakes': startAs('summary') } });
    await start();
    const statement = (await screen.findByRole('textbox', { name: 'Your goal in one or two sentences' })) as HTMLTextAreaElement;
    expect(statement.value).toBe(fx.views.summary!.statement_draft);
    expect(screen.queryByRole('button', { name: 'Done for now' })).toBeNull();
    const tutor = screen.getByRole('checkbox', { name: 'Send my goal to the tutor' }) as HTMLInputElement;
    const compile = screen.getByRole('checkbox', { name: 'Use my goal when lessons are compiled' }) as HTMLInputElement;
    expect([tutor.checked, compile.checked]).toEqual([false, false]);
    expect(document.getElementById(tutor.getAttribute('aria-describedby') ?? '')?.textContent).toBe(
      (fx.views.start!.consent_texts as Record<string, string>).tutor,
    );
    fireEvent.click(tutor);
    await press('Approve');
    expect(server.writes().at(-1)).toEqual({
      method: 'POST',
      path: `/api/goal/intakes/${I}/approve`,
      body: {
        statement: fx.views.summary!.statement_draft,
        outcome: 'Run the synthetic service without paging the team at night',
        why: null,
        evidence: 'Two weeks without a night page',
        experience: null,
        obstacle: null,
        if_then: null,
        use_contexts: [{ where: '', how: 'Weekly on-call for the synthetic service' }],
        goal_kind: 'apply_at_work',
        self_level: null,
        consent_tutor: true,
        consent_compile: false,
      },
    });
    expect(await screen.findByText('Your goal is saved.')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Open your goal' }).getAttribute('href')).toBe(`/courses/${C}/goal`);
  });

  it('refuses Approve from the empty summary in the client', async () => {
    const { server } = await mount({ goalKey: { course_id: C } }, { overrides: { 'POST /api/goal/intakes': { status: 201, body: { ...body('summary_empty'), frame: 'f', consent_texts: fx.views.start!.consent_texts } } } });
    await start();
    const statement = (await screen.findByRole('textbox', { name: 'Your goal in one or two sentences' })) as HTMLTextAreaElement;
    expect(statement.value).toBe('');
    expect((screen.getByRole('textbox', { name: 'What you will be able to do' }) as HTMLTextAreaElement).value).toBe('');
    const before = server.writes().length;
    await press('Approve');
    expect(await screen.findByText('Use 1 to 500 characters.')).toBeTruthy();
    expect(server.writes().length).toBe(before);
  });

  it('notes a cap at Q8', async () => {
    await mount({}, { overrides: { 'POST /api/goal/intakes': { status: 201, body: { ...body('summary_capped'), frame: 'f', consent_texts: fx.views.start!.consent_texts } } } });
    await start();
    expect(await screen.findByText('The interview reached its time limit; here is what you said so far.')).toBeTruthy();
    cleanup();
    await mount({}, { overrides: { 'POST /api/goal/intakes': { status: 201, body: { ...body('summary_capped_turns'), frame: 'f', consent_texts: fx.views.start!.consent_texts } } } });
    await start();
    expect(await screen.findByText('The interview reached its question limit; here is what you said so far.')).toBeTruthy();
  });

  it('offers Q6 for redo only with a course, and posts the chosen slot', async () => {
    let r = await mount({}, { overrides: { 'POST /api/goal/intakes': startAs('summary') } });
    await start();
    const select = (await screen.findByRole('combobox', { name: 'Redo a question' })) as HTMLSelectElement;
    expect([...select.options].map((o) => o.value)).toEqual(['Q1', 'Q2', 'Q3', 'Q4', 'Q7']);
    fireEvent.change(select, { target: { value: 'Q3' } });
    await press('Redo');
    expect(r.server.writes().at(-1)).toEqual({ method: 'POST', path: `/api/goal/intakes/${I}/redo`, body: { slot: 'Q3' } });
    cleanup();
    r = await mount({ goalKey: { course_id: C } }, { overrides: { 'POST /api/goal/intakes': startAs('summary') } });
    await start();
    const withCourse = (await screen.findByRole('combobox', { name: 'Redo a question' })) as HTMLSelectElement;
    expect([...withCourse.options].map((o) => o.value)).toEqual(['Q1', 'Q2', 'Q3', 'Q4', 'Q6', 'Q7']);
  });

  it('posts Done for now', async () => {
    const { server } = await mount();
    await start();
    await press('Done for now');
    expect(server.writes().at(-1)).toEqual({ method: 'POST', path: `/api/goal/intakes/${I}/done`, body: {} });
    expect(await screen.findByRole('textbox', { name: 'Your goal in one or two sentences' })).toBeTruthy();
  });
});

describe('the intake panel: answers and focus (FR-GOAL-26)', () => {
  const failing = (code: string) => ({ 'POST /api/goal/intakes': startAs('summary'), [`POST /api/goal/intakes/${I}/approve`]: refusal(code), [`POST /api/goal/intakes/${I}/redo`]: refusal(code) });

  it('re-reads on step_stale and pending with one line', async () => {
    for (const code of ['step_stale', 'pending']) {
      const { server } = await mount({}, { overrides: { [`POST /api/goal/intakes/${I}/steps`]: refusal(code) } });
      await start();
      type(await screen.findByRole('textbox'), 'x');
      await press('Answer');
      expect(await screen.findByText('This interview moved on (another tab or a finished follow-up); here is where it stands.')).toBeTruthy();
      expect(server.log.at(-1)).toMatchObject({ method: 'GET', path: `/api/goal/intakes/${I}` });
      cleanup();
    }
  });

  it('maps not_attached, redo_limit and no_course', async () => {
    await mount({}, { overrides: failing('not_attached') });
    await start();
    await press('Approve');
    expect(await screen.findByText('Create the course first; then approve your goal.')).toBeTruthy();
    cleanup();
    await mount({}, { overrides: failing('redo_limit') });
    await start();
    await press('Redo');
    expect(await screen.findByText('You can redo at most 3 questions.')).toBeTruthy();
    cleanup();
    await mount({}, { overrides: { ...failing('redo_limit'), [`POST /api/goal/intakes/${I}/redo`]: { status: 409, body: { error: 'no_course' } } } });
    await start();
    await press('Redo');
    expect(await screen.findByText('That question needs the course; create it first.')).toBeTruthy();
  });

  it('returns to the unstarted panel on intake_unknown; shows course_unknown', async () => {
    await mount({}, { overrides: { [`POST /api/goal/intakes/${I}/steps`]: { status: 404, body: { error: 'intake_unknown' } } } });
    await start();
    type(await screen.findByRole('textbox'), 'x');
    await press('Answer');
    expect(await screen.findByText('That interview is gone; you can start again.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Set your goal' })).toBeTruthy();
    cleanup();
    await mount({}, { overrides: { [`POST /api/goal/intakes/${I}/steps`]: refusal('course_unknown') } });
    await start();
    type(await screen.findByRole('textbox'), 'x');
    await press('Answer');
    expect(await screen.findByText('This course no longer exists.')).toBeTruthy();
  });

  it('re-reads once (no start, no remount) when the host adds a course id to a started panel', async () => {
    const { server, rerender } = await mount();
    await start();
    type(await screen.findByRole('textbox'), 'half typed');
    // The host's attach (WEB-PLAN FR-IMPORT-6) is a state change: the server bumps the intake's step.
    await server.fetch('/api/goal/attach', { method: 'POST', body: JSON.stringify({ material_id: 'up-1', course_id: C }) });
    const writes = server.writes().length;
    await act(async () => {
      rerender({ goalKey: { material_id: 'up-1', course_title: 'Synthetic book', course_id: C } });
    });
    await waitFor(() => expect(server.log.at(-1)).toMatchObject({ method: 'GET', path: `/api/goal/intakes/${I}` }));
    expect(server.writes().length).toBe(writes);
    expect(answerBox().value).toBe('half typed');
    type(answerBox(), 'now sent');
    await press('Answer');
    expect(server.writes().at(-1)!.body).toEqual({ step: 2, answer: 'now sent' });
  });

  it('shows the attach problem with a Retry, and the draft_exists line with a link', async () => {
    const onRetryAttach = vi.fn();
    await mount({ attachProblem: 'network', onRetryAttach, goalKey: { material_id: 'up-1', course_title: 'x', course_id: C } });
    expect(screen.getByText('Could not link your goal to the new course.')).toBeTruthy();
    await press('Retry');
    expect(onRetryAttach).toHaveBeenCalledTimes(1);
    cleanup();
    await mount({ attachProblem: 'draft_exists', goalKey: { material_id: 'up-1', course_title: 'x', course_id: C } });
    expect(screen.getByText('This course already has an open goal interview; continue it on its goal page.')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Open your goal' }).getAttribute('href')).toBe(`/courses/${C}/goal`);
  });

  it('moves focus to each new step, a poll-resolved one included', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let reads = 0;
    await mount({}, {
      overrides: {
        [`POST /api/goal/intakes/${I}/steps`]: viewAs('pending'),
        [`GET /api/goal/intakes/${I}`]: () => ((reads += 1), reads < 2 ? viewAs('pending') : viewAs('q1_probe_model')),
      },
    });
    await start();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('textbox')));
    type(answerBox(), 'x');
    await press('Answer');
    await waitFor(() => expect(document.activeElement?.textContent).toBe('Thinking of a follow-up question…'));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2500);
    });
    await screen.findByText('Follow-up question from the model');
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('textbox')));
  });
});

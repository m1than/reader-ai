// @trace FR-GOAL-28 VEC-GOAL-1
// The goal editor at Q8 and on the goal page: trimmed and nulled bodies, the caps and their messages, use contexts,
// chips cleared to null, and the two body shapes.
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import type { ComponentProps } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { readYaml } from '../app/testing/fixtures';
import { load } from '../app/testing/load';
import { goalFixture } from './testkit';

type Mod = typeof import('./GoalEditor');

const fx = goalFixture();
const L = fx.ids.lessons;

afterEach(cleanup);

const initial = {
  statement: 'Run the service calmly.',
  outcome: 'Run the service',
  why: null,
  evidence: 'Two quiet weeks',
  experience: null,
  obstacle: null,
  if_then: null,
  use_contexts: [{ where: '', how: 'Weekly on-call' }],
  goal_kind: 'apply_at_work',
  self_level: null,
  focus_lessons: [L[0]!],
  skip_lessons: [L[2]!],
  consent: { tutor: false, compile: true },
};

const mount = async (props: Partial<ComponentProps<Mod['GoalEditor']>>) => {
  const { GoalEditor } = await load<Mod>(() => import('./GoalEditor'));
  expect(GoalEditor).toBeTypeOf('function');
  const onSubmit = vi.fn(async (_body: Record<string, unknown>) => undefined);
  render(<GoalEditor mode="page" initial={initial} onSubmit={onSubmit} {...props} />);
  return onSubmit;
};
const box = (name: string) => screen.getByRole('textbox', { name }) as HTMLTextAreaElement | HTMLInputElement;
const type = (name: string, value: string) => fireEvent.change(box(name), { target: { value } });
const save = async (label = 'Save') => {
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: label }));
  });
};

describe('the goal editor (FR-GOAL-28)', () => {
  it('takes its enums and caps from intake.yaml (VEC-GOAL-1)', async () => {
    const { GOAL_KINDS, SELF_LEVELS, CAPS } = await load<Mod>(() => import('./GoalEditor'));
    const { FOCUS_MAX } = await load<typeof import('./LessonPicks')>(() => import('./LessonPicks'));
    const { ANSWER_CHARS, PENDING_POLL_MS } = await load<typeof import('./IntakePanel')>(() => import('./IntakePanel'));
    const script = readYaml<{ caps: { answer_chars: number }; fields: Record<string, unknown> }>('spec/fixtures/SRV-GOAL/intake.yaml');
    expect([...GOAL_KINDS]).toEqual(script.fields.goal_kind);
    expect([...SELF_LEVELS]).toEqual(script.fields.self_level);
    expect(CAPS).toEqual({ text: script.fields.text_chars, where: script.fields.where_chars, how: script.fields.how_chars, uses: script.fields.use_contexts_max });
    expect(FOCUS_MAX).toBe(script.fields.focus_lessons_max);
    expect(ANSWER_CHARS).toBe(script.caps.answer_chars);
    const bounds = readYaml<{ bounds: { pending_poll_ms: number } }>('spec/modules/SRV-GOAL.yaml').bounds;
    expect(PENDING_POLL_MS).toBe(bounds.pending_poll_ms);
  });

  it('sends the whole version body on the goal page: trimmed, empty fields null, lessons from the boxes, consent unchanged', async () => {
    const lessons = L.map((id, i) => ({ id, title: `Synthetic lesson ${i + 1}` }));
    const onSubmit = await mount({ lessons });
    type('Your goal in one or two sentences', '  A new statement  ');
    type('What you will be able to do', '   ');
    type('Why it matters', ' Fewer pages ');
    fireEvent.click(screen.getAllByRole('checkbox', { name: /^Focus/ })[1]!);
    await save();
    expect(onSubmit).toHaveBeenCalledWith({
      statement: 'A new statement',
      outcome: null,
      why: 'Fewer pages',
      evidence: 'Two quiet weeks',
      experience: null,
      obstacle: null,
      if_then: null,
      use_contexts: [{ where: '', how: 'Weekly on-call' }],
      goal_kind: 'apply_at_work',
      self_level: null,
      focus_lessons: [L[0], L[1]],
      skip_lessons: [L[2]],
      consent: { tutor: false, compile: true },
    });
  });

  it('sends FR-GOAL-11’s keys at Q8: no lesson key, chips always (null for Not set), consent as checked', async () => {
    const onSubmit = await mount({ mode: 'q8', consentTexts: { tutor: 'T', compile: 'C' }, submitLabel: 'Approve' });
    expect(screen.queryByRole('checkbox', { name: /^Focus/ })).toBeNull();
    fireEvent.change(screen.getByRole('combobox', { name: 'Kind of goal' }), { target: { value: '' } });
    fireEvent.click(screen.getByRole('checkbox', { name: 'Use my goal when lessons are compiled' }));
    await save('Approve');
    expect(onSubmit).toHaveBeenCalledWith({
      statement: 'Run the service calmly.',
      outcome: 'Run the service',
      why: null,
      evidence: 'Two quiet weeks',
      experience: null,
      obstacle: null,
      if_then: null,
      use_contexts: [{ where: '', how: 'Weekly on-call' }],
      goal_kind: null,
      self_level: null,
      consent_tutor: false,
      consent_compile: true,
    });
  });

  it('starts the Q8 consent boxes unchecked whatever the initial value', async () => {
    await mount({ mode: 'q8', consentTexts: { tutor: 'T', compile: 'C' }, submitLabel: 'Approve' });
    const boxes = [screen.getByRole('checkbox', { name: 'Send my goal to the tutor' }), screen.getByRole('checkbox', { name: 'Use my goal when lessons are compiled' })] as HTMLInputElement[];
    expect(boxes.map((b) => b.checked)).toEqual([false, false]);
  });

  it('checks the caps in code points and names the field’s cap; sends nothing', async () => {
    const onSubmit = await mount({});
    type('Your goal in one or two sentences', '');
    await save();
    expect(screen.getByText('Use 1 to 500 characters.')).toBeTruthy();
    type('Your goal in one or two sentences', '😀'.repeat(500));
    type('Why it matters', 'x'.repeat(501));
    await save();
    expect(screen.getByText('Use at most 500 characters.')).toBeTruthy();
    type('Why it matters', 'ok');
    fireEvent.change(screen.getAllByRole('textbox', { name: 'Where' })[0]!, { target: { value: 'w'.repeat(121) } });
    await save();
    expect(screen.getByText('Use at most 120 characters.')).toBeTruthy();
    fireEvent.change(screen.getAllByRole('textbox', { name: 'Where' })[0]!, { target: { value: 'w' } });
    fireEvent.change(screen.getAllByRole('textbox', { name: 'How' })[0]!, { target: { value: 'h'.repeat(201) } });
    await save();
    expect(screen.getByText('Use at most 200 characters.')).toBeTruthy();
    expect(onSubmit).not.toHaveBeenCalled();
    const statement = box('Your goal in one or two sentences');
    expect(statement.getAttribute('aria-invalid')).toBeNull();
    expect(Number(statement.getAttribute('maxLength') ?? statement.getAttribute('maxlength'))).toBeGreaterThanOrEqual(500);
  });

  it('adds up to three places of use, removes one, and drops a context with both parts empty', async () => {
    const onSubmit = await mount({});
    const add = () => fireEvent.click(screen.getByRole('button', { name: 'Add a place of use' }));
    add();
    add();
    expect(screen.getAllByRole('textbox', { name: 'Where' })).toHaveLength(3);
    expect(screen.queryByRole('button', { name: 'Add a place of use' })).toBeNull();
    fireEvent.change(screen.getAllByRole('textbox', { name: 'Where' })[1]!, { target: { value: ' Team review ' } });
    fireEvent.click(screen.getAllByRole('button', { name: 'Remove' })[0]!);
    expect(screen.getAllByRole('textbox', { name: 'Where' })).toHaveLength(2);
    await save();
    expect((onSubmit.mock.calls[0]![0] as { use_contexts: unknown }).use_contexts).toEqual([{ where: 'Team review', how: '' }]);
  });
});

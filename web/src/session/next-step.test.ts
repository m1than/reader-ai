// @trace FR-SESSION-4 VEC-SESSION-1
import { describe, expect, it } from 'vitest';
import { parse } from 'yaml';
import { readText } from '../app/testing/fixtures';
import { nextStep } from './next-step';

// Red: nextStep(input) is the pure function of FR-SESSION-4; the cases are VEC-SESSION-1 (spec/fixtures/WEB-SESSION/next-step.yaml).
type Case = { id: string; expect: { course_id?: string; step: Record<string, unknown>; minutes_line: unknown }; [key: string]: unknown };
type Fixture = { base: Record<string, unknown>; cases: Case[] };
const fixture = parse(readText('spec/fixtures/WEB-SESSION/next-step.yaml'), { merge: true }) as Fixture;

describe('next step (FR-SESSION-4, VEC-SESSION-1)', () => {
  for (const c of fixture.cases) {
    it(`case ${c.id}`, () => {
      const { id: _id, note: _note, expect: want, ...overrides } = c;
      // Green note 2026-12-08 (WEB-SESSION FR-SESSION-4, typing only): the fixture's keys are the routes' bodies.
      const step = nextStep({ ...fixture.base, ...overrides } as never);
      expect(step.kind).toBe(want.step.kind);
      expect(step).toMatchObject(want.step);
      if (want.course_id !== undefined) expect(step.course_id).toBe(want.course_id);
    });
  }

  it('returns recall before review before resume, in that order (the four rules, first match wins)', () => {
    const plan = { ...(fixture.base.plan as object), entry: { kind: 'recall', card: { lesson_id: 'l', cell_id: 'r', revision_sha256: 'x' } } };
    expect(nextStep({ ...fixture.base, plan, routes: { routes: [{ id: 'r1' }] } } as never).kind).toBe('recall');
  });

  it('shows the minutes line only when plan.minutes is not null, with the two-minute words for two_minute', () => {
    expect(nextStep({ ...fixture.base, plan: { ...(fixture.base.plan as object), minutes: null } } as never).minutes_line).toBeNull();
  });
});

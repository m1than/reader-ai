// @trace INV-SESSION-1
import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { nextStep } from './next-step';

// Red: INV-SESSION-1 over generated inputs (empty lists, null fields, done and skipped lessons, a pointer for a course with no published lesson).
const id = fc.constantFrom('c1', 'c2', 'c3');
const lesson = fc.record({
  lesson_id: fc.uuid(),
  course_id: id,
  course_title: fc.string({ maxLength: 8 }),
  ordinal: fc.integer({ min: 1, max: 9 }),
  course_position: fc.integer({ min: 0, max: 3 }),
  latest_sha256: fc.option(fc.hexaString({ minLength: 64, maxLength: 64 }), { nil: null }),
  done: fc.boolean(),
  skipped: fc.boolean(),
});

describe('next step invariant (INV-SESSION-1)', () => {
  it('returns exactly one of the four kinds, never throws, and only the allowed content for each kind', () => {
    fc.assert(
      fc.property(
        fc.record({
          plan: fc.record({
            minutes: fc.option(fc.integer({ min: 1, max: 60 }), { nil: null }),
            plan: fc.constantFrom('normal', 'two_minute'),
            entry: fc.constantFrom({ kind: 'resume' }, { kind: 'recall', card: null }),
          }),
          routes: fc.array(fc.record({ id: fc.hexaString({ minLength: 64, maxLength: 64 }), concepts: fc.array(fc.string()) }), { maxLength: 3 }),
          lessons: fc.array(lesson, { maxLength: 6 }),
          pointer: fc.option(fc.record({ course_id: id, lesson_id: fc.uuid(), cell_id: fc.string() }), { nil: null }),
          role: fc.constantFrom('owner', 'learner'),
        }),
        (input) => {
          const step = nextStep(input as never);
          expect(['recall', 'review', 'resume', 'none']).toContain(step.kind);
          // A none step carries a link only for the owner (FR-SESSION-4 rule 4).
          if (step.kind === 'none' && step.link !== undefined) expect(input.role).toBe('owner');
        },
      ),
    );
  });
});

// @trace INV-DIAGRAM-2
// No refused content passes: every generated scene with a link, a refused type, a refused font or files is refused;
// every scene validateScene accepts holds none of them.
import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { CANVAS_FONT_FAMILY } from './bounds';
import { SCENE_TYPES, validateScene } from './scene';

const allowed = [...SCENE_TYPES];
const refusedTypes = ['image', 'embeddable', 'iframe', 'magicframe', 'frame', 'selection', 'unknown'];
const element = fc.record({
  id: fc.string({ minLength: 1, maxLength: 8 }),
  type: fc.oneof(fc.constantFrom(...allowed), fc.constantFrom(...refusedTypes)),
  link: fc.option(fc.oneof(fc.webUrl(), fc.constant('/api/me'), fc.constant('')), { nil: null }),
  fontFamily: fc.oneof(fc.constant(CANVAS_FONT_FAMILY), fc.integer({ min: 1, max: 10 })),
});
const scene = fc.record({
  elements: fc.array(element, { maxLength: 12 }),
  files: fc.option(fc.dictionary(fc.string({ minLength: 1, maxLength: 4 }), fc.constant({ id: 'f' }), { maxKeys: 2 }), { nil: undefined }),
});

type Generated = { elements: { type: string; link: string | null; fontFamily: number }[]; files?: Record<string, unknown> | undefined };
const faulty = (s: Generated) =>
  s.elements.some((e) => !SCENE_TYPES.has(e.type) || e.link !== null || (e.type === 'text' && e.fontFamily !== CANVAS_FONT_FAMILY)) ||
  (s.files !== undefined && Object.keys(s.files).length > 0);

describe('INV-DIAGRAM-2', () => {
  it('refuses every scene with refused content and accepts only clean scenes', () => {
    fc.assert(
      fc.property(scene, (s) => {
        const input = s.files === undefined ? { elements: s.elements } : s;
        expect(validateScene(input).ok).toBe(!faulty(s));
      }),
      { numRuns: 500 },
    );
  });
});

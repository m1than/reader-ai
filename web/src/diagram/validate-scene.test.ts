// @trace FR-DIAGRAM-7 VEC-DIAGRAM-2
// validateScene over VEC-DIAGRAM-2: the spike's hostile scene, one case per code, an unknown top-level key and an
// appState; the caps at and over their bounds. It never repairs.
import { describe, expect, it } from 'vitest';
import { BOUNDS } from './bounds';
import { validateScene } from './scene';
import { SCENES } from './testing';

const expand = (c: (typeof SCENES.cases)[number]): unknown => {
  if (c.generate === undefined) return c.scene;
  const [kind, n] = c.generate.split(':') as [string, string];
  const scene = structuredClone(c.scene) as { elements: Record<string, unknown>[] };
  const first = scene.elements[0] as Record<string, unknown>;
  if (kind === 'elements') return { elements: Array.from({ length: Number(n) }, (_, i) => ({ ...first, id: `e${i}` })) };
  // bytes: pad the one text element so the scene's JSON is exactly n bytes.
  const empty = new TextEncoder().encode(JSON.stringify({ elements: [{ ...first, text: '' }] })).length;
  return { elements: [{ ...first, text: 'x'.repeat(Number(n) - empty) }] };
};

describe('validateScene (VEC-DIAGRAM-2)', () => {
  it.each(SCENES.cases.map((c) => [c.name, c] as const))('%s', (_n, c) => {
    const scene = expand(c);
    const before = JSON.stringify(scene);
    const r = validateScene(scene);
    expect(r.ok ? [] : [...r.codes].sort()).toEqual([...c.codes].sort());
    expect(JSON.stringify(scene)).toBe(before);
  });

  it('generates the byte cases at exactly their size', () => {
    const at = SCENES.cases.find((c) => c.generate === `bytes:${BOUNDS.scene_json_bytes}`);
    expect(new TextEncoder().encode(JSON.stringify(expand(at!))).length).toBe(BOUNDS.scene_json_bytes);
  });

  it('hands over only the elements of an accepted scene', () => {
    const r = validateScene({ elements: [{ id: 'r', type: 'rectangle' }], files: {} });
    expect(r.ok && Object.keys(r.value)).toEqual(['elements']);
  });
});

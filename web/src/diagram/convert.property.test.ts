// @trace INV-DIAGRAM-1
// Conversion and reading agree: for generated valid specs (edges with and without labels) and every role, the
// package's converter output passes validateScene and fromScene returns exactly the shown pairs, with no unbound or
// undirected arrow, free text or new shape.
import './testing';
import { convertToExcalidrawElements } from '@excalidraw/excalidraw';
import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { dedupe, fromScene, validateScene } from './scene';
import { type CanvasRole, type DiagramSpec, RELS, shownEdges, toExcalidraw, validate } from './spec';

const CITE = `spn:${'0123456789abcdef'.repeat(4)}:p1:0-10`;
const specArb: fc.Arbitrary<DiagramSpec> = fc
  .integer({ min: 2, max: 12 })
  .chain((n) =>
    fc.record({
      labels: fc.array(fc.stringMatching(/^[A-Za-zА-Яа-я0-9][A-Za-zА-Яа-я0-9 ]{0,20}$/), { minLength: n, maxLength: n }),
      edges: fc.uniqueArray(
        fc.record({
          from: fc.integer({ min: 0, max: n - 1 }),
          to: fc.integer({ min: 0, max: n - 1 }),
          rel: fc.constantFrom(...RELS),
          label: fc.option(fc.stringMatching(/^[a-z][a-z ]{0,15}$/), { nil: undefined }),
        }).filter((e) => e.from !== e.to),
        {
          minLength: 1,
          maxLength: 16,
          selector: (e) => (e.rel === 'contrasts' ? `c|${Math.min(e.from, e.to)}|${Math.max(e.from, e.to)}` : `${e.from}|${e.to}|${e.rel}`),
        },
      ),
      blankNodes: fc.array(fc.boolean(), { minLength: n, maxLength: n }),
      blankEdges: fc.array(fc.boolean(), { minLength: 16, maxLength: 16 }),
    }).map(({ labels, edges, blankNodes, blankEdges }) => ({
      id: 'dia:generated',
      nodes: labels.map((l, i) => ({ id: `n${i}`, label: l.trim() === '' ? `N${i}` : l })),
      edges: edges.map((e, i) => ({
        id: `e${i}`, from: `n${e.from}`, to: `n${e.to}`, rel: e.rel, cite: CITE,
        ...(e.label === undefined ? {} : { label: e.label }),
      })),
      blank: [
        ...labels.map((_, i) => `n${i}`).filter((_, i) => blankNodes[i]),
        ...edges.map((_, i) => `e${i}`).filter((_, i) => blankEdges[i]),
      ],
    })),
  );

const key = (p: readonly [string, string]) => p.join('>');

describe('INV-DIAGRAM-1', () => {
  it('toExcalidraw passes validateScene and fromScene reads exactly the shown pairs', () => {
    fc.assert(
      fc.property(specArb, fc.constantFrom<CanvasRole>('worked', 'completion', 'draw'), (spec, role) => {
        expect(validate(spec).ok).toBe(true);
        const elements = toExcalidraw(spec, role, 'en', convertToExcalidrawElements);
        expect(validateScene({ elements }).ok).toBe(true);
        const r = fromScene(elements, spec);
        const want = dedupe(shownEdges(spec, role).map((e) => [e.from, e.to] as const)).map(key).sort();
        expect(r.pairs.map(key).sort()).toEqual(want);
        expect([r.unbound_arrows, r.undirected_arrows, r.free_texts, r.new_shapes]).toEqual([0, 0, 0, 0]);
      }),
      { numRuns: 150 },
    );
  });
});

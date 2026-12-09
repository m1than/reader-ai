// @trace FR-DIAGRAM-12 VEC-DIAGRAM-3
// VEC-DIAGRAM-3: ADR-0047 Decision 3's graph cases through diff and refusePairs, Decision 6's drawn-view cases
// through diffDrawn.
import { describe, expect, it } from 'vitest';
import { diff, diffDrawn, refusePairs } from './diff';
import type { Pair, Rel } from './spec';
import { GRAPH } from './testing';

const generated = (spec: string, nodes: string[]): Pair[] => {
  const n = Number(spec.split(':')[1]);
  const all: Pair[] = [];
  for (const a of nodes) for (const b of nodes) if (a !== b) all.push([a, b]);
  return all.slice(0, n);
};

describe('graph items (Decision 3)', () => {
  it.each(GRAPH.graph.cases.map((c) => [c.name, c] as const))('%s', (_n, c) => {
    const response = c.generate === undefined ? (c.response ?? []) : generated(c.generate, GRAPH.graph.nodes);
    const refused = refusePairs(response, GRAPH.graph.nodes);
    if (c.refused !== undefined) {
      expect(refused).toBe(c.refused);
      return;
    }
    expect(refused).toBeNull();
    expect(diff(response, c.key)).toEqual({ outcome: c.outcome, missing: c.missing, reversed: c.reversed, extra: c.extra });
  });
});

describe('drawn views (Decision 6)', () => {
  it.each(GRAPH.drawn.map((c) => [c.name, c] as const))('%s', (_n, c) => {
    const hidden = c.hidden.map(([from, to, rel]) => ({ from, to, rel: rel as Rel }));
    expect(diffDrawn(c.drawn, hidden)).toEqual({ missing: c.missing, reversed: c.reversed, extra: c.extra });
  });
});

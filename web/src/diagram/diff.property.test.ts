// @trace INV-DIAGRAM-4
// diff is total and consistent with ADR-0047 Decision 3 over generated keys and responses on the same nodes,
// antiparallel keys included.
import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { diff } from './diff';
import type { Pair } from './spec';

const nodes = ['a', 'b', 'c', 'd', 'e'];
const pair = fc.tuple(fc.constantFrom(...nodes), fc.constantFrom(...nodes)).filter(([x, y]) => x !== y) as fc.Arbitrary<Pair>;
const k = (p: Pair) => `${p[0]}>${p[1]}`;

describe('INV-DIAGRAM-4', () => {
  it('counts by the definition and is correct iff S = K', () => {
    fc.assert(
      fc.property(fc.array(pair, { minLength: 1, maxLength: 12 }), fc.array(pair, { maxLength: 14 }), (key, response) => {
        const K = new Set(key.map(k));
        const S = new Set(response.map(k));
        const kOnly = [...K].filter((x) => !S.has(x));
        const sOnly = new Set([...S].filter((x) => !K.has(x)));
        const reversed = kOnly.filter((x) => sOnly.has(x.split('>').reverse().join('>'))).length;
        const r = diff(response, key);
        expect(r.reversed).toBe(reversed);
        expect(r.missing).toBe(kOnly.length - reversed);
        expect(r.extra).toBe(sOnly.size - reversed);
        expect(r.missing).toBeGreaterThanOrEqual(0);
        expect(r.extra).toBeGreaterThanOrEqual(0);
        const equal = K.size === S.size && [...K].every((x) => S.has(x));
        expect(r.outcome).toBe(S.size === 0 ? 'skipped' : equal ? 'correct' : 'incorrect');
      }),
      { numRuns: 1000 },
    );
  });
});

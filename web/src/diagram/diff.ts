// WEB-DIAGRAM FR-DIAGRAM-12, INV-DIAGRAM-4: ADR-0047 Decision 3's graph counts (`diff`) and Decision 6's drawn-view
// counts (`diffDrawn`), for display only; the server's grade and counts are the ones recorded. Also the client's
// refusal of a response the server would refuse.
import { BOUNDS } from './bounds';
import { dedupe } from './scene';
import type { Pair, Rel } from './spec';

export interface Counts { missing: number; reversed: number; extra: number }
export type Outcome = 'correct' | 'incorrect' | 'skipped';

const key = (p: Pair) => `${p[0]}\u0000${p[1]}`;

/** reversed = |{(a,b) in K\S : (b,a) in S\K}|, missing = |K\S| - reversed, extra = |S\K| - reversed. */
const count = (k: readonly Pair[], s: readonly Pair[]): Counts => {
  const ks = new Set(k.map(key));
  const ss = new Set(s.map(key));
  const kOnly = k.filter((p) => !ss.has(key(p)));
  const sOnly = new Set(s.filter((p) => !ks.has(key(p))).map(key));
  const reversed = kOnly.filter((p) => sOnly.has(key([p[1], p[0]]))).length;
  return { missing: kOnly.length - reversed, reversed, extra: sOnly.size - reversed };
};

/** Decision 3: a graph item's outcome and counts. */
export const diff = (pairs: readonly Pair[], keyPairs: readonly Pair[]): Counts & { outcome: Outcome } => {
  const s = dedupe(pairs);
  const k = dedupe(keyPairs);
  const c = count(k, s);
  const equal = s.length === k.length && c.missing === 0 && c.reversed === 0 && c.extra === 0;
  return { ...c, outcome: s.length === 0 ? 'skipped' : equal ? 'correct' : 'incorrect' };
};

export interface HiddenEdge { from: string; to: string; rel: Rel }

/** Decision 6: counts against the edges a completion or draw view hid, with the contrasts merge. */
export const diffDrawn = (pairs: readonly Pair[], hidden: readonly HiddenEdge[]): Counts => {
  const directed = dedupe(hidden.filter((e) => e.rel !== 'contrasts').map((e) => [e.from, e.to] as const));
  const dset = new Set(directed.map(key));
  const undirected = dedupe(
    hidden
      .filter((e) => e.rel === 'contrasts' && !dset.has(key([e.from, e.to])) && !dset.has(key([e.to, e.from])))
      .map((e) => [e.from, e.to].sort() as unknown as Pair),
  );
  let rest = dedupe(pairs).filter((p) => !dset.has(key(p)));
  const unmatchedDirected = directed.filter((p) => !new Set(dedupe(pairs).map(key)).has(key(p)));
  let unmatchedUndirected = 0;
  for (const [a, b] of undirected) {
    const i = rest.findIndex((p) => (p[0] === a && p[1] === b) || (p[0] === b && p[1] === a));
    if (i === -1) unmatchedUndirected += 1;
    else rest = rest.filter((_, j) => j !== i);
  }
  const restSet = new Set(rest.map(key));
  const reversed = unmatchedDirected.filter((p) => restSet.has(key([p[1], p[0]]))).length;
  return { missing: unmatchedDirected.length - reversed + unmatchedUndirected, reversed, extra: rest.length - reversed };
};

export type PairRefusal = 'pair_unknown_node' | 'pair_self_loop' | 'pairs_too_many';
/** The client refuses what the server would refuse (before deduplication, as posted). */
export const refusePairs = (pairs: readonly Pair[], nodeIds: readonly string[]): PairRefusal | null => {
  if (pairs.length > BOUNDS.response_pairs) return 'pairs_too_many';
  const ids = new Set(nodeIds);
  if (pairs.some(([a, b]) => !ids.has(a) || !ids.has(b))) return 'pair_unknown_node';
  if (pairs.some(([a, b]) => a === b)) return 'pair_self_loop';
  return null;
};

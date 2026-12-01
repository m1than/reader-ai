// The tutor bench (SRV-TUTOR VEC-TUTOR-7, NFR-TUTOR-1..3): the question set (questions-v2, 40 independent
// questions over all 23 chapters, with v03 replaced by t01), the merge of runs over several UTC days, and the
// summary. Used by the owner slice suite's `tutor-bench` step (e2e/web/live/owner.slice.ts), which asks over the
// HTTP API. Pure functions; nothing here sees an answer's text.

export const GATE_N = 40; // exactly the 40: a 0.9 tutor passes the 0.8 bar 98.5 % of the time, a 0.7 tutor 11 % (iid)
export const REPLACE: Readonly<Record<string, string>> = { v03: 't01' }; // v03's premise is not in the book
export const THRESHOLDS = { p95_s: 30, mean_usd: 0.06, grounded_share: 0.8 } as const; // NFR-TUTOR-1, -2, -3
export const QUESTION_CAP_USD = 0.3; // SRV-TUTOR bounds.question_cap_usd
export const SPEND_CAP_USD = GATE_N * QUESTION_CAP_USD; // NFR-TUTOR-1's bench spend bound, $12, enforced by mayAsk
export const FIND_BUDGET = 21000; // SRV-SEARCH policy channels.tutor.budget_max: the predictor's POST /api/find budget

export class BenchError extends Error {
  override name = 'BenchError';
}

export interface BenchQuestion {
  id: string;
  chapter: number;
  gold_pages: number[];
  question: string;
}

/** questions-v2 in its order, each replaced id swapped for its fixed question; exactly GATE_N unique ids. */
export const benchSet = (v2: BenchQuestion[], fixed: BenchQuestion[]): BenchQuestion[] => {
  const byId = new Map(fixed.map((q) => [q.id, q]));
  const set = v2.map((q) => {
    const replacement = REPLACE[q.id];
    if (replacement === undefined) return q;
    const f = byId.get(replacement);
    if (f === undefined) throw new BenchError(`fixed question ${replacement} missing`);
    return f;
  });
  if (set.length !== GATE_N || new Set(set.map((q) => q.id)).size !== GATE_N) {
    throw new BenchError(`the bench set must be exactly ${GATE_N} unique questions`);
  }
  return set;
};

/** Nearest rank: rank ceil(0.95 n) of the samples sorted ascending. */
export const p95 = (xs: number[]): number => {
  const s = [...xs].sort((a, b) => a - b);
  return s[Math.ceil(0.95 * s.length) - 1]!;
};

export interface BenchRecord {
  id: string;
  chapter: number;
  question_id: string | null;
  state: string | null;
  wall_s: number;
  usd: number;
  output_tokens: number;
  thinking_tokens: number | null;
  grounded: boolean;
  insufficient: boolean;
  blocks: number;
  blocks_with_verified_quote: number;
  gold_in_find: boolean; // a gold page among the pages of find's L1 cards (the retrieval predictor, NFR-TUTOR-3)
  gold_cited: boolean; // a page the answer cites is a gold page
  // SRV-TUTOR tutor_partial_v2 (VEC-TUTOR-7 as revised)
  gaps: number; // the stored answer's gap markers
  outcome: Outcome;
  blocks_uncited: number; // blocks with no citation (the P4 rule's caveat count)
  gaps_in_sources: number; // gaps sharing 5 consecutive words with a sent source (reported only)
}

export type Outcome = 'grounded' | 'grounded_partial' | 'ungrounded';
const OUTCOMES: readonly Outcome[] = ['grounded', 'grounded_partial', 'ungrounded'];

/** The stored outcome; an answer stored before tutor_partial_v2 has none, so grounded decides (VEC-TUTOR-7). */
export const outcomeOf = (state: string | null, grounded: boolean, stored: unknown): Outcome => {
  if (state !== 'answered') return 'ungrounded';
  if (typeof stored === 'string' && (OUTCOMES as readonly string[]).includes(stored)) return stored as Outcome;
  return grounded ? 'grounded' : 'ungrounded';
};

/** Whether any of `pages` is one of the question's gold pages. */
export const hitsGold = (pages: number[], gold: number[]): boolean => pages.some((p) => gold.includes(p));

// SRV-INGEST's page locator: spn:<sha256>:p<page>:<start>-<end>[#…]; line locators, sec: and legacy ids have no page.
const PAGE_LOCATOR = /^spn:([0-9a-f]{64}):p([1-9][0-9]{0,4}):[0-9]+-[0-9]+/;

/** The pages of a find response's L1 card ids, in response order, of `material` only when given (VEC-TUTOR-7). */
export const findPages = (cards: ReadonlyArray<{ id: string; layer: string }>, material?: string): number[] =>
  cards.flatMap((c) => {
    const m = c.layer === 'L1' ? PAGE_LOCATOR.exec(c.id) : null;
    return m && (material === undefined || m[1] === material) ? [Number(m[2])] : [];
  });

/** The record written before a question is asked (VEC-TUTOR-7): counted as asked, not grounded and $0.30 to the cap. */
export const pendingRecord = (q: { id: string; chapter: number }, gold_in_find: boolean): BenchRecord => ({
  id: q.id, chapter: q.chapter, question_id: null, state: null, wall_s: 0, usd: 0, output_tokens: 0,
  thinking_tokens: null, grounded: false, insufficient: false, blocks: 0, blocks_with_verified_quote: 0,
  gold_in_find, gold_cited: false, gaps: 0, outcome: 'ungrounded', blocks_uncited: 0,
  gaps_in_sources: 0,
});

const TERMINAL_STATES = new Set(['answered', 'failed', 'expired', 'refused']);
const micro = (usd: number) => Math.round(usd * 1e6);
/**
 * The driver's spend cap (VEC-TUTOR-7): may one more question be asked? `records` are every record of every run file
 * and of this run, not merged (a question recorded twice spent twice). A record without a terminal state counts as at
 * least a whole question cap, since its spend is not known yet.
 */
export const mayAsk = (records: ReadonlyArray<BenchRecord>, cap = SPEND_CAP_USD): boolean => {
  const spent = records.reduce(
    (a, r) => a + micro(r.state !== null && TERMINAL_STATES.has(r.state) ? r.usd : Math.max(r.usd, QUESTION_CAP_USD)),
    0,
  );
  return spent + micro(QUESTION_CAP_USD) <= micro(cap);
};

/**
 * The check made after this run's pending record (at `slot`) is on disk and the directory re-read: every other
 * run's records and this run's others, with the own pending record standing for the one more question.
 */
export const mayAskWithPending = (
  others: ReadonlyArray<ReadonlyArray<BenchRecord>>, mine: ReadonlyArray<BenchRecord>, slot: number, cap = SPEND_CAP_USD,
): boolean => mayAsk([...others.flat(), ...mine.filter((_, i) => i !== slot)], cap);

/** The records of several runs (oldest first), one per question id: a later run's record replaces an earlier one. */
export const mergeRuns = (runs: BenchRecord[][]): BenchRecord[] => {
  const byId = new Map<string, BenchRecord>();
  for (const run of runs) {
    for (const r of run) {
      byId.delete(r.id);
      byId.set(r.id, r);
    }
  }
  return [...byId.values()];
};

const round = (x: number, digits: number) => +x.toFixed(digits);
// A question's cost: answered ones, and expired ones that spent something; failed, refused and unspent expired
// records do not describe it (NFR-TUTOR-2).
const costed = (r: BenchRecord) => r.state === 'answered' || (r.state === 'expired' && r.usd > 0);
const split = (rs: BenchRecord[]) => {
  const grounded = rs.filter((r) => r.grounded).length;
  return { n: rs.length, grounded, share: rs.length ? round(grounded / rs.length, 4) : null };
};

/** The numbers of the merged runs; NFRs are decided only when the records are exactly the bench set's ids. */
export const summary = (records: BenchRecord[], setIds: string[]) => {
  const n = records.length;
  const ids = new Set(records.map((r) => r.id));
  const gate_n_met =
    n === GATE_N && ids.size === GATE_N && setIds.length === GATE_N && setIds.every((id) => ids.has(id));
  const blocks = records.reduce((a, r) => a + r.blocks, 0);
  const verified = records.reduce((a, r) => a + r.blocks_with_verified_quote, 0);
  const spent = records.filter(costed);
  const p95_s = n ? p95(records.map((r) => r.wall_s)) : null;
  const mean_usd = spent.length ? round(spent.reduce((a, r) => a + r.usd, 0) / spent.length, 6) : null;
  const grounded_share = n ? round(records.filter((r) => r.grounded).length / n, 4) : null;
  // tutor_partial_v2: reported only; NFR-TUTOR-3 stays on grounded_share until the owner decides
  const outcomes = Object.fromEntries(OUTCOMES.map((o) => [o, records.filter((r) => r.outcome === o).length])) as Record<Outcome, number>;
  const partial_share = n ? round(outcomes.grounded_partial / n, 4) : null;
  const verified_share = n ? round((outcomes.grounded + outcomes.grounded_partial) / n, 4) : null;
  const per_chapter: Record<string, { n: number; grounded: number }> = {};
  for (const r of records) {
    const c = (per_chapter[String(r.chapter)] ??= { n: 0, grounded: 0 });
    c.n += 1;
    if (r.grounded) c.grounded += 1;
  }
  return {
    n,
    p95_s,
    mean_usd,
    grounded_share,
    partial_share,
    verified_share,
    outcomes,
    insufficient_share: n ? round(records.filter((r) => r.insufficient).length / n, 4) : null,
    verified_block_share: blocks ? round(verified / blocks, 4) : null,
    gold_cited_share: n ? round(records.filter((r) => r.gold_cited).length / n, 4) : null,
    // A miss with the gold page retrieved is the tutor's; without it, retrieval's (NFR-TUTOR-3).
    grounded_given_gold_in_find: {
      in_find: split(records.filter((r) => r.gold_in_find)),
      not_in_find: split(records.filter((r) => !r.gold_in_find)),
    },
    per_chapter,
    gate_n_met,
    pass: {
      'NFR-TUTOR-1': gate_n_met && p95_s !== null && p95_s <= THRESHOLDS.p95_s,
      'NFR-TUTOR-2': gate_n_met && mean_usd !== null && mean_usd <= THRESHOLDS.mean_usd,
      'NFR-TUTOR-3': gate_n_met && grounded_share !== null && grounded_share >= THRESHOLDS.grounded_share,
    },
  };
};

// SRV-TUTOR FR-TUTOR-15 (paired SRV-OBS FR-OBS-23): the files the bench writes. The records file is the MLflow
// upload, VEC-OBS-5 `bench_results.tutor` exactly: a header above the per-question records (ids, states, flags,
// timings, costs only); the summary is a report, VEC-TUTOR-8 `tutor_summary` exactly. Neither holds prose.
export const BENCH_SET = 'tutor-bench-v2';
export interface BenchHeader {
  date: string; // YYYY-MM-DD (UTC)
  branch: string;
  commit: string; // a bare git sha, 7..40 hex
  lesson_id: string;
}
const HEADER_RULES: ReadonlyArray<[keyof BenchHeader, RegExp]> = [
  ['date', /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/],
  ['branch', /^[A-Za-z0-9._/-]{1,100}$/],
  ['commit', /^[0-9a-f]{7,40}$/],
  ['lesson_id', /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/],
];
const RECORD_KEYS: ReadonlyArray<keyof BenchRecord> = [
  'id', 'chapter', 'question_id', 'state', 'wall_s', 'usd', 'output_tokens', 'thinking_tokens', 'grounded',
  'insufficient', 'blocks', 'blocks_with_verified_quote', 'gold_in_find', 'gold_cited', 'gaps', 'outcome',
  'blocks_uncited', 'gaps_in_sources',
];

const checkedHeader = (h: BenchHeader) => {
  for (const [key, rule] of HEADER_RULES) {
    if (!rule.test(h[key])) throw new BenchError(`bench header ${key} does not match ${rule.source}`);
  }
  return { kind: 'tutor' as const, date: h.date, branch: h.branch, commit: h.commit, lesson_id: h.lesson_id, set: BENCH_SET };
};

/** The records file: the header and each record with exactly BenchRecord's keys. */
export const recordsFile = (header: BenchHeader, records: BenchRecord[]) => ({
  ...checkedHeader(header),
  records: records.map((r) => Object.fromEntries(RECORD_KEYS.map((k) => [k, r[k]]))),
});

/** The summary report of the merged records (VEC-TUTOR-8): numbers, states and ids only. */
export const summaryFile = (header: BenchHeader, records: BenchRecord[], setIds: string[], runs = 1) => {
  const s = summary(records, setIds);
  const states: Record<string, number> = {};
  for (const r of records) if (r.state !== null) states[r.state] = (states[r.state] ?? 0) + 1;
  const walls = records.map((r) => r.wall_s).sort((a, b) => a - b);
  const p50 = walls.length ? walls[Math.ceil(0.5 * walls.length) - 1]! : 0;
  const thinking = records.map((r) => r.thinking_tokens ?? 0).filter((t) => t > 0);
  return {
    ...checkedHeader(header),
    runs,
    n: s.n,
    states,
    failed: records
      .filter((r) => r.state === 'failed')
      .map((r) => ({ id: r.id, chapter: r.chapter, wall_s: r.wall_s, usd: r.usd, output_tokens: r.output_tokens, error_code: null })),
    grounded_share: s.grounded_share ?? 0,
    partial_share: s.partial_share ?? 0,
    verified_share: s.verified_share ?? 0,
    outcomes: s.outcomes,
    insufficient_share: s.insufficient_share ?? 0,
    verified_block_share: s.verified_block_share ?? 0,
    gold_cited_share: s.gold_cited_share ?? 0,
    grounded_given_gold_in_find: s.grounded_given_gold_in_find,
    per_chapter: Object.fromEntries(Object.entries(s.per_chapter).map(([c, v]) => [c, [v.n, v.grounded]])),
    latency_s: { p50, p95: s.p95_s ?? 0, max: walls.length ? walls[walls.length - 1]! : 0 },
    mean_usd: s.mean_usd ?? 0,
    total_usd: round(records.reduce((a, r) => a + r.usd, 0), 6),
    output_tokens_mean: records.length ? round(records.reduce((a, r) => a + r.output_tokens, 0) / records.length, 1) : 0,
    thinking_tokens_nonzero: { count: thinking.length, values: thinking },
    nfr: {
      gate_n_met: s.gate_n_met,
      'NFR-TUTOR-1_p95_le_30s': s.pass['NFR-TUTOR-1'],
      'NFR-TUTOR-2_mean_le_0.06': s.pass['NFR-TUTOR-2'],
      'NFR-TUTOR-3_grounded_ge_0.8': s.pass['NFR-TUTOR-3'],
    },
  };
};

// @trace VEC-TUTOR-7 NFR-TUTOR-1 NFR-TUTOR-2 NFR-TUTOR-3
import { describe, expect, test } from 'vitest';
import { readText, readYaml } from '../app/testing/fixtures';
import {
  BenchError, benchSet, FIND_BUDGET, findPages, GATE_N, hitsGold, mayAsk, mayAskWithPending, mergeRuns, outcomeOf, p95, pendingRecord, QUESTION_CAP_USD,
  recordsFile, SPEND_CAP_USD, summary, THRESHOLDS, type BenchQuestion, type BenchRecord,
} from './bench';

type Bench = { set: { source: string; replace: Record<string, string> }; fixed: { source: string; id: string }[]; gate_n: number };
type Spec = { nfr: { id: string; threshold: number }[] };
const bench = () => readYaml<Bench>('spec/fixtures/SRV-TUTOR/bench.yaml');
const nfr = (id: string) => readYaml<Spec>('spec/modules/SRV-TUTOR.yaml').nfr.find((n) => n.id === id)!.threshold;
const v2 = () => readYaml<{ questions: BenchQuestion[] }>('spikes/embeddings-local/questions-v2.yaml').questions;
const fixed = () => readYaml<{ questions: BenchQuestion[] }>('spec/fixtures/SRV-TUTOR/bench-fixed.yaml').questions;
const ids = () => benchSet(v2(), fixed()).map((q) => q.id);

const record = (over: Partial<BenchRecord> = {}): BenchRecord => ({
  id: 'v01', chapter: 1, question_id: null, state: 'answered', wall_s: 5, usd: 0.05, output_tokens: 300, thinking_tokens: 0,
  grounded: true, insufficient: false, blocks: 2, blocks_with_verified_quote: 2, gold_in_find: true, gold_cited: true,
  gaps: 0, outcome: 'grounded', blocks_uncited: 0, gaps_in_sources: 0,
  ...over,
});
const forSet = (over: (i: number) => Partial<BenchRecord> = () => ({})) =>
  benchSet(v2(), fixed()).map((q, i) => record({ id: q.id, chapter: q.chapter, ...over(i) }));

describe('bench set (VEC-TUTOR-7)', () => {
  test('is questions-v2 with v03 replaced by t01: 40 independent questions over all 23 chapters', () => {
    const b = bench();
    expect(b.set).toEqual({ source: 'spikes/embeddings-local/questions-v2.yaml', replace: { v03: 't01' } });
    expect(b.fixed).toEqual([{ source: 'spec/fixtures/SRV-TUTOR/bench-fixed.yaml', id: 't01' }]);
    expect(GATE_N).toBe(b.gate_n);
    const set = benchSet(v2(), fixed());
    expect(set).toHaveLength(40);
    expect(new Set(set.map((q) => q.id)).size).toBe(40);
    expect(set.map((q) => q.id)).not.toContain('v03');
    expect(set[2]!.id).toBe('t01'); // in v03's place
    expect(new Set(set.map((q) => q.chapter)).size).toBe(23);
    expect(set.every((q) => q.question.length > 0 && q.gold_pages.length > 0)).toBe(true);
  });

  test('refuses a set that is not exactly the 40', () => {
    expect(() => benchSet(v2().slice(1), fixed())).toThrow(BenchError);
    expect(() => benchSet(v2(), [])).toThrow(BenchError);
    expect(() => benchSet([...v2(), v2()[0]!], fixed())).toThrow(BenchError);
  });
});

describe('bench runs and summary (NFR-TUTOR-1..3)', () => {
  test('p95 is nearest rank', () => {
    expect(p95([1])).toBe(1);
    expect(p95(Array.from({ length: 20 }, (_, i) => 20 - i))).toBe(19);
    expect(p95(Array.from({ length: 40 }, (_, i) => i + 1))).toBe(38);
  });

  test('runs merge by question id, a later run replacing an earlier record', () => {
    const all = forSet();
    const day1 = all.slice(0, 25);
    const day2 = [...all.slice(24), { ...day1[0]!, grounded: false }];
    const merged = mergeRuns([day1, day2]);
    expect(merged).toHaveLength(40);
    expect(new Set(merged.map((r) => r.id))).toEqual(new Set(ids()));
    expect(merged.find((r) => r.id === day1[0]!.id)!.grounded).toBe(false);
    expect(summary(merged, ids()).gate_n_met).toBe(true);
    expect(summary(day1, ids()).gate_n_met).toBe(false); // day 1 alone decides nothing
    expect(mergeRuns([])).toEqual([]);
  });

  test('thresholds come from the spec and the gate is exactly the 40', () => {
    expect(THRESHOLDS).toEqual({ p95_s: nfr('NFR-TUTOR-1'), mean_usd: nfr('NFR-TUTOR-2'), grounded_share: nfr('NFR-TUTOR-3') });
    const all = forSet((i) => ({ grounded: i >= 4, insufficient: i < 3, blocks_with_verified_quote: i < 4 ? 1 : 2 }));
    const s = summary(all, ids());
    expect(s).toMatchObject({
      n: 40, p95_s: 5, mean_usd: 0.05, grounded_share: 0.9, insufficient_share: 0.075, verified_block_share: 0.95,
      gate_n_met: true, pass: { 'NFR-TUTOR-1': true, 'NFR-TUTOR-2': true, 'NFR-TUTOR-3': true },
    });
    expect(Object.keys(s.per_chapter)).toHaveLength(23);
    expect(Object.values(s.per_chapter).reduce((a, c) => a + c.n, 0)).toBe(40);
    const ch1 = all.filter((r) => r.chapter === 1);
    expect(s.per_chapter['1']).toEqual({ n: ch1.length, grounded: ch1.filter((r) => r.grounded).length });
    const partial = summary(all.slice(0, 39), ids());
    expect(partial.gate_n_met).toBe(false);
    expect(partial.pass).toEqual({ 'NFR-TUTOR-1': false, 'NFR-TUTOR-2': false, 'NFR-TUTOR-3': false });
    expect(summary([...all.slice(0, 39), record({ id: 'v99' })], ids()).gate_n_met).toBe(false);
  });

  test('mean cost counts answered questions and expired ones that spent something', () => {
    const all = forSet((i) => (i < 4 ? { state: i < 2 ? 'failed' : 'refused', usd: 0 } : { usd: 0.06 }));
    expect(summary(all, ids()).mean_usd).toBe(0.06);
    const expired = forSet((i) =>
      i === 0 ? { state: 'expired', usd: 0 } : i === 1 ? { state: 'expired', usd: 0.03 } : { usd: 0.06 },
    );
    // 38 answered at 0.06 and one expired at 0.03 count; the unspent expired one does not
    expect(summary(expired, ids()).mean_usd).toBe(+((38 * 0.06 + 0.03) / 39).toFixed(6));
    const failing = summary(forSet((i) => ({ wall_s: i === 39 ? 99 : 40, usd: 0.07, grounded: i % 2 === 0 })), ids());
    expect(failing.pass).toEqual({ 'NFR-TUTOR-1': false, 'NFR-TUTOR-2': false, 'NFR-TUTOR-3': false });
    expect(summary([], ids()).n).toBe(0);
  });

  test('grounded is split by whether find returned a gold page (NFR-TUTOR-3, VEC-TUTOR-8)', () => {
    // 25 questions with a gold page among find's L1 cards (23 grounded, 22 citing it); 15 without (3 grounded)
    const all = forSet((i) =>
      i < 25
        ? { gold_in_find: true, grounded: i < 23, gold_cited: i < 22 }
        : { gold_in_find: false, grounded: i < 28, gold_cited: false, insufficient: i >= 28 },
    );
    const s = summary(all, ids());
    expect(s.grounded_given_gold_in_find).toEqual({
      in_find: { n: 25, grounded: 23, share: 0.92 },
      not_in_find: { n: 15, grounded: 3, share: 0.2 },
    });
    expect(s).not.toHaveProperty('grounded_given_gold_in_top8');
    expect(s.gold_cited_share).toBe(0.55);
    expect(hitsGold([61, 72], [71, 72])).toBe(true);
    expect(hitsGold([61, 70], [71, 72])).toBe(false);
    expect(hitsGold([], [71])).toBe(false);
    expect(s.grounded_share).toBe(0.65);
    expect(summary([], ids()).grounded_given_gold_in_find).toEqual({
      in_find: { n: 0, grounded: 0, share: null },
      not_in_find: { n: 0, grounded: 0, share: null },
    });
  });

  test('marked partial answers are counted apart; NFR-TUTOR-3 stays on the full grounded share (tutor_partial_v2)', () => {
    // 28 grounded, 6 grounded_partial, 6 ungrounded
    const all = forSet((i) =>
      i < 28 ? {} : i < 34 ? { grounded: false, outcome: 'grounded_partial', gaps: 1 } : { grounded: false, outcome: 'ungrounded', blocks_uncited: 1 },
    );
    const s = summary(all, ids());
    expect(s.outcomes).toEqual({ grounded: 28, grounded_partial: 6, ungrounded: 6 });
    expect(s.grounded_share).toBe(0.7);
    expect(s.partial_share).toBe(0.15);
    expect(s.verified_share).toBe(0.85);
    expect(s.pass['NFR-TUTOR-3']).toBe(false); // 0.85 verified does not pass the 0.8 bar on grounded 0.7
    expect(summary([], ids())).toMatchObject({ partial_share: null, verified_share: null });
  });

  test('the outcome comes from the stored answer, else from grounded; a record not answered is ungrounded', () => {
    expect(outcomeOf('answered', false, 'grounded_partial')).toBe('grounded_partial');
    expect(outcomeOf('answered', true, undefined)).toBe('grounded'); // an answer stored before tutor_partial_v2
    expect(outcomeOf('answered', false, undefined)).toBe('ungrounded');
    expect(outcomeOf('answered', true, 'nonsense')).toBe('grounded');
    expect(outcomeOf('failed', false, 'grounded')).toBe('ungrounded');
    expect(outcomeOf(null, false, undefined)).toBe('ungrounded');
  });
});

describe('the predictor through POST /api/find (VEC-TUTOR-7, NFR-TUTOR-3)', () => {
  const sha = 'a'.repeat(64);
  test('the budget is the tutor channel maximum of the shipped policy', () => {
    const policy = JSON.parse(readText('server/src/reader/search/policy/policy.json')) as {
      channels: Record<string, { budget_default: number; budget_max: number }>;
    };
    expect(FIND_BUDGET).toBe(policy.channels.tutor!.budget_max);
    expect(FIND_BUDGET).toBe(policy.channels.owner!.budget_max);
    expect(FIND_BUDGET).toBe(21000); // kl_revision_wide: the tutor find budget
  });

  test('pages come from the L1 cards\' page locators only', () => {
    const cards = [
      { id: `spn:${sha}:p12:0-40`, layer: 'L1' },
      { id: `spn:${sha}:p7:5-90#b`, layer: 'L1' },
      { id: `spn:${sha}:p12:41-80`, layer: 'L1' },
      { id: `spn:${sha}:p99:0-10`, layer: 'L0' }, // not L1: ignored
      { id: `spn:${sha}:p98:0-10`, layer: 'L2' },
      { id: `spn:${sha}:docs%2Fa.md:L1-4`, layer: 'L1' }, // a line locator has no page
      { id: `sec:${sha}:3`, layer: 'L1' },
      { id: `${sha}:17`, layer: 'L1' }, // a legacy id: not a locator
    ];
    expect(findPages(cards)).toEqual([12, 7, 12]);
    expect(findPages([])).toEqual([]);
    expect(hitsGold(findPages(cards), [7])).toBe(true);
    expect(hitsGold(findPages(cards), [99, 98])).toBe(false);
  });

  test('with the material given, only its locators count (another material\'s page is not a gold page)', () => {
    const other = 'b'.repeat(64);
    const cards = [
      { id: `spn:${other}:p7:0-40`, layer: 'L1' },
      { id: `spn:${sha}:p12:0-40`, layer: 'L1' },
    ];
    expect(findPages(cards)).toEqual([7, 12]);
    expect(findPages(cards, sha)).toEqual([12]);
    expect(findPages(cards, other)).toEqual([7]);
  });
});

describe('the spend cap is enforced by the runner (NFR-TUTOR-1: ≤ 40 × question_cap_usd)', () => {
  const bounds = () => readYaml<{ bounds: { question_cap_usd: number } }>('spec/modules/SRV-TUTOR.yaml').bounds;

  test('the cap is 40 × the question cap of the spec, $12', () => {
    expect(QUESTION_CAP_USD).toBe(bounds().question_cap_usd);
    expect(SPEND_CAP_USD).toBeCloseTo(GATE_N * bounds().question_cap_usd, 9);
    expect(SPEND_CAP_USD).toBeCloseTo(12, 9);
  });

  test('a question is asked only while the recorded spend plus one question cap stays within the cap', () => {
    expect(mayAsk([])).toBe(true);
    expect(mayAsk([record({ usd: 11.7 })])).toBe(true); // 11.70 + 0.30 = 12.00
    expect(mayAsk([record({ usd: 11.71 })])).toBe(false);
    expect(mayAsk(forSet(() => ({ usd: 0.3 })).slice(0, 39))).toBe(true); // 39 × 0.30 + 0.30 = 12.00
    expect(mayAsk(forSet(() => ({ usd: 0.3 })))).toBe(false);
    expect(mayAsk([record({ usd: 1 })], 1.2)).toBe(false); // a lower cap is honoured
    expect(mayAsk([record({ usd: 0.9 })], 1.2)).toBe(true);
  });

  test('a question with no terminal state counts as a whole question cap (its spend is unknown)', () => {
    const spent = [record({ usd: 11.45 })];
    expect(mayAsk(spent)).toBe(true); // 11.45 + 0.30
    expect(mayAsk([...spent, record({ id: 'x1', state: 'answered', usd: 0.01 })])).toBe(true); // 11.46 + 0.30
    expect(mayAsk([...spent, record({ id: 'x1', state: 'queued', usd: 0 })])).toBe(false); // 11.75 + 0.30 > 12
    expect(mayAsk([...spent, record({ id: 'x2', state: null, usd: 0 })])).toBe(false);
    // a known spend above the question cap counts as itself: 11.25 + 0.50 + 0.30 > 12 (with 0.30 it would pass)
    expect(mayAsk([record({ usd: 11.25 }), record({ id: 'x3', state: 'queued', usd: 0.5 })])).toBe(false);
  });

  test('every run in the bench directory counts, also records of a question asked again', () => {
    const day1 = forSet(() => ({ usd: 0.3 })).slice(0, 30); // 9.00
    const again = day1.slice(0, 10); // the same ids recorded once more (another run with READER_TUTOR_BENCH_FROM)
    expect(mayAsk([...day1, ...again])).toBe(false); // 12.00 + 0.30 > 12
    expect(mayAsk(mergeRuns([day1, again]))).toBe(true); // why the runner must not pass merged records
  });

  test('an insufficient state is not terminal for the cap: it counts at least a whole question cap', () => {
    expect(mayAsk([record({ usd: 11.45 }), record({ id: 'x1', state: 'insufficient', usd: 0 })])).toBe(false);
  });

  test('a pending record (written before the ask) counts as a whole question cap and as asked', () => {
    const q = benchSet(v2(), fixed())[0]!;
    const p = pendingRecord(q, true);
    expect(Object.keys(p).sort()).toEqual(Object.keys(record()).sort());
    expect(p).toMatchObject({ id: q.id, chapter: q.chapter, question_id: null, state: null, usd: 0, grounded: false,
      gold_in_find: true, gold_cited: false, gaps: 0, outcome: 'ungrounded', blocks_uncited: 0, gaps_in_sources: 0 });
    expect(mayAsk([record({ usd: 11.45 })])).toBe(true);
    expect(mayAsk([record({ usd: 11.45 }), p])).toBe(false); // 11.45 + 0.30 + 0.30 > 12
    // a crash leaves it in the run file: on resume it is in the merged ids (never re-asked) and not grounded
    const merged = mergeRuns([[p]]);
    expect(merged.map((r) => r.id)).toEqual([q.id]);
    expect(summary(merged, ids()).grounded_share).toBe(0);
    // and the records file still validates its keys (VEC-OBS-5 allows a null state)
    const file = recordsFile({ date: '2026-11-29', branch: 'V/kl-tutor-find', commit: 'd468dbf',
      lesson_id: '20000000-0000-4000-8000-0000000000bb' }, [p]);
    expect(file.records[0]).toMatchObject({ state: null, usd: 0 });
  });

  test('two runs starting at once: each checks the cap with its own pending record written, seeing the other\'s', () => {
    const q = benchSet(v2(), fixed())[0]!;
    const base = [record({ id: 'x0', usd: 11.45 })];
    const mine = [pendingRecord(q, true)];
    const theirs = pendingRecord({ id: 'x9', chapter: 1 }, false);
    // alone: 11.45 + 0.30 (own pending, the one more question) ≤ 12
    expect(mayAskWithPending([base], mine, 0)).toBe(true);
    // the other run's pending record is on disk too: 11.45 + 0.30 + 0.30 > 12, so this run refuses
    expect(mayAskWithPending([base, [theirs]], mine, 0)).toBe(false);
    // the own pending record is not counted twice; a record of this run before it is counted
    expect(mayAskWithPending([[record({ usd: 11.7 })]], mine, 0)).toBe(true); // 11.70 + 0.30 = 12.00
    expect(mayAskWithPending([[record({ usd: 11.7 })]], [record({ id: 'x2', usd: 0.01 }), ...mine], 1)).toBe(false);
  });

  test('the owner slice suite writes a pending record, then re-reads the directory and checks the cap before every ask', () => {
    const src = readText('e2e/web/live/owner.slice.ts');
    const body = src.slice(src.indexOf("test('tutor-bench:"));
    const ask = body.indexOf('/ask`');
    const loop = body.indexOf('for (const q of set.slice(from))');
    const pending = body.indexOf('records.push(pendingRecord(q, goldFound));', loop);
    const written = body.indexOf('report();', pending);
    const reread = body.indexOf('prior = otherRuns();', pending);
    const check = body.indexOf('mayAskWithPending(prior, records, slot)', pending);
    const refused = body.indexOf('records.splice(slot, 1)', check);
    expect(loop).toBeGreaterThan(0);
    for (const at of [pending, written, reread, check, refused]) {
      expect(at).toBeGreaterThan(loop);
      expect(at).toBeLessThan(ask);
    }
    expect(pending).toBeLessThan(written);
    expect(written).toBeLessThan(reread);
    expect(reread).toBeLessThan(check);
    expect(check).toBeLessThan(refused);
    expect(body.indexOf('records[slot] = {', ask)).toBeGreaterThan(ask); // the pending record is replaced after polling
    expect(body.indexOf('records.splice(slot, 1)', ask)).toBeGreaterThan(ask); // and removed on a 429 (nothing asked)
    expect(body).toContain('expect(found.judge_ran');
    expect(body).toContain('findPages(found.cards, plan().material.sha256)');
    expect(body).toContain("stoppedBy = 'spend_cap'");
    expect(body).toContain('budget: FIND_BUDGET');
    expect(body).toContain("post('/api/find'");
    expect(body).not.toContain('/api/search');
  });
});

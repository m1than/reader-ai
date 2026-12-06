# Spike: pack-links — where a pair link run is stored (ADR-0039 B2, B10)

**Question** (ADR-0039 B2 and B10 `pack-links`; task `S7.spike.pack-links`; plan `docs/plans/finish-v1-2026-12.md`
track A7). A link run for the unordered pair {P, Q} of active base packs is an overlay whose version hashes both
pack ids, their overlays, the approved concept set and the builder version. Where is it stored?

- **Variant A**: in an overlay of the later pack, one overlay per pack holding all its pair runs.
- **Variant B**: in one overlay per pair.

Pre-registered 2026-12-07 (commit c7722520), before any measured run. **Revised 2026-12-07 after deep-reviewer
round 1 (changes), before any measured run:** independent reference and storage invariants in the property test,
a biased operation strategy with coverage floors, concept families so that pack-level blocking matters, the
definition of "later" stated as a choice with the other reading reported, negative controls, and the deviations
and void conditions below. **Revised again 2026-12-07 after round 2 (changes), before any measured run:** the
dirty check ignores `results/`; `add` and `remove` carry twice the weight and the re-add floor is 30; the
follow-up task for the facet filters exists in docs/progress.yaml; A's placement is checked against the current
manifest overlays (so a run recomputed after approve 1 → 2 → 1 is checked again); the positive control covers the
mixed-version pairs `measure.py` uses; the coverage file carries its commit and time. **Revised again
2026-12-07 after round 3 (changes), before any measured run:** the floors come from the committed model-only probe
`probe.py` (half its five-seed minimum), because doubling `add` and `remove` had lowered the rebuild counts.

## What is built

Pure Python, no database, no model call, $0. Shipped code never imports it.

- `links.py`: the shared model. A material has base packs, one per parse version. A pack's 12 spans and their
  concept mentions are a pure function of (material, version), and a new version shifts some offsets, so a rebuild
  is a new base pack with different span locators (P2). Concepts come from per-material families: m0–m3 share a
  Bitcoin family; m4 and m5 an Ethereum family; m6 mentions only the term `t-key`; m7 shares nothing. A pair run
  follows B4 steps 3–5: blocking by shared canonical concept, a symmetric top-m cut (m = 2, cosine stand-in ≥ τ =
  0.35), then the link judge, **replayed** from `recorded.json` by key (pair input hash, judge@version). A missing
  key raises; nothing is generated at run time. Two approved concept sets: version 2 merges `t-key` into
  `con:bip-32` (an alias merge, B2 "Concept identity across packs"), so m6 shares with m0–m3 only under set 2.
- `record.py`: the committed generator of `recorded.json` (1,190 outputs over 8 materials × 3 versions × both
  approved sets). The labels are drawn once from a seeded generator, **not** from a model: the property and the
  counts depend only on the outputs being fixed and keyed, not on their values. `pair_input` hashes the two
  locators only, so two parse versions with an unchanged locator share a judge output; harmless here.
- `variant_a.py`, `variant_b.py`: the two storage variants with the same operations (`add`, `remove`, `rebuild`,
  `approve`, `links`) and counters (`built` overlays, `rows` link rows written). Both follow B2: runs only for
  pairs sharing a concept; on activation, runs for every active partner that has none; a link is visible only when
  its run is current and both ends are active (P5).
- `mutants.py`: negative controls, one mutant per hazard with a sequence that must fail the checks.

**"Later" (chosen, initial value).** Variant A stores a run in the overlay of the pack activated more recently, by
manifest order (P4: every activation is a manifest entry). A rebuild creates a new base pack (P2), which is
activated last, so it is the later pack of every pair it joins; a re-added pack is activated again and is later
than the packs already active. Why: B2 says "the later pack", and a rebuilt pack is a different pack from the one
it replaces. The other reading, "the pack of the later-added source", keeps a rebuilt pack in its material's
place; `measure.py` reports its counts (`A_source_order_reported`), which are not judged. The reviewer computed
that under that reading A rebuilds 2, 2, 1 overlays on the three sources (mean 1.67), 17% fewer than B's 2, so the
pick would flip to B; RESULT.md states both.

**Deviations from the B10 row.**
1. **Data.** B10 names Bashir plus two openly licensed sources (BIP texts, Bitcoin Optech topics). Neither stage-7
   source is ingested in any database the agent may use (no `reader up`), and the storage question does not depend
   on span text, so the three sources are synthetic stand-ins `m0`, `m1`, `m2`. Row counts are synthetic.
2. **Facet filters not run.** B10's second question (the `role`, `reliability`, `as_of` filters and the
   current-state rule, measured with the `retrieval-ablation` method) needs three ingested sources with profiles,
   the extended evaluation set and graded runs, so a paid evaluation on a running stack. Its result here is "not
   measured"; the filters stay as SRV-SEARCH ships them (null in every route). It moves to the follow-up task
   `S7.spike.facet-filters` (docs/progress.yaml), and does not affect the storage pick.
3. **Run inputs.** B2's run version also hashes each pack's profile, vector and concept-evidence overlay versions.
   The model hashes only the two pack ids, the approved-set version and the judge and builder versions; no
   operation switches a pack overlay. A profile switch would behave like an approved-set change restricted to one
   pack's pairs, which the `approve` operation already exercises.
4. **Out of scope:** rollback (activating an older pack of a material while a newer one exists, P4), GC and purge.

**Line counts compare two toy files, not production cost.** A carries an explicit manifest and activation order; B
derives visibility from a dict of every pair overlay ever built and has no per-pack manifest, so B2's manifest
shape (per pack, its overlay versions) would need an extension for B that this count does not include. A also
drops other approved versions from a rewritten overlay and never reuses an old overlay version, while B reuses
any, so an approve 1 → 2 → 1 sequence rebuilds in A and costs 0 in B; that skews the reported approve counts only.

## Arms and metrics

| Metric | How | N | Judged or reported |
| --- | --- | --- | --- |
| Property | `test_property.py`: Hypothesis sequences of 2–4 seeded `add`s, then 3–36 operations over 8 materials (`add`, `remove`, `rebuild` up to version 3, `approve` 1 or 2). After **every** operation: `links()` equals `links.fresh` over the test's own expected state (material → version, active set, approved version), never the store's; the runs the store holds at the current approved version are exactly the runs of pairs that were active together and shared a concept (A: by run key; B: by run version, one overlay per run version); in A each new run sits in the overlay of the pair's later-activated pack | 500 examples per variant, `derandomize=True` | Judged: pass iff all 500 pass |
| Lines of code | `measure.py` `loc`: lines of the variant file holding a code token, docstrings and comments excluded; `links.py` is shared and not counted | 1 per variant | Judged |
| Overlays rebuilt on a pack rebuild | `measure.py`: activate the three sources in order, rebuild one, count overlays built by that operation; once per source; the mean of the three | 3 per variant | Judged (three sources) |
| Same on eight sources; rows written per rebuild; overlays and rows on an approved-set change; A under the other reading of "later" | `measure.py` | — | Reported |

On this model the judged overlay counts follow from the construction (A: 1; B: the number of sharing partners)
and the line counts are static, so the measurement confirms a construction; the evidence that either variant is
correct is the property test. The property test must run in one process with all its tests in file order (no
`-k`, no xdist): the floor test reads counters the property test fills.

## Decision rule (ADR-0039 B10, written there before this spike)

1. Both variants must pass the property test. If one fails, the other is picked if it passes; if both fail, no
   variant is picked and the task blocks for the owner.
2. Pick the variant with fewer lines of code, unless the other rebuilds ≥ 30% fewer overlays on a pack rebuild
   (initial value, ADR-0039 B10): then pick the other. Two additions (chosen, initial value: B10 names neither):
   "overlays on a pack rebuild" is the mean over rebuilding each of the three sources once, and "≥ 30% fewer"
   means mean_other ≤ 0.7 × mean_fewer-loc. A tie in lines of code goes to the variant with the smaller mean; a tie
   on both, or a fewer-lines mean of 0, picks none and the task blocks for the owner.

## Void conditions

- A positive control fails (`test_positive_controls`): no link with all 8 materials active; m0–m7 share; m0–m6
  share under set 1 or not under set 2; any pair of the three stand-ins fails to share at any version (the means
  would degenerate).
- A negative control passes (`test_negative_controls`): any mutant in `mutants.py` survives its sequence.
- A coverage floor is missed (`test_zz_coverage_floors`, counts in `results/property-coverage.json`), per variant,
  of 500 examples: two packs active 232; an approved-set change with a pair active 62; a rebuild of an active pack
  with a partner 59; a re-add of a removed pack next to a partner 19; a rebuild of an inactive pack then its add
  12; an active non-sharing pair 207; a merge that creates sharing 22. Source (chosen rule, initial value): each
  floor is half the minimum, rounded down, of `probe.py`, which drives only the reference `Model` with the
  committed strategy at seeds 1–5 (500 examples each, no variant code): minima 464, 124, 118, 39, 24, 415, 44.
  The real test uses Hypothesis' derandomized seed, not 1–5, so the probe shows the range to expect.
- Fewer than 500 examples ran for a variant, or the run errors on a missing recorded key.
- `recorded.json` differs from what `record.py` writes at the run commit (`git diff --exit-code recorded.json`).
- `measure.py` raises (its own assertion that each rebuild's links equal the expected set), or reports `dirty`.
- The measured run's commit is not the reviewed pre-registration commit or a later commit touching only README,
  RESULT.md or `results/`.

## Expected outcome (stated before the run)

Both pass. B has fewer lines (about 35 against about 55). A rebuilds 1 overlay per rebuild, B one per sharing
partner (2 on the three sources), so A rebuilds 50% fewer and the rule picks **A**. Under the other reading of
"later" A would not clear 30%. A rewrites every run of the rebuilt pack's overlay, so its rows per rebuild are
not lower than B's.

## Cost

$0: no model call, no network, no container. No ledger row.

## No re-roll

A measured pass or fail is final for this configuration. A changed configuration (m, τ, the universe, the
operations, the strategy, the floors, the LOC rule, the reading of "later", N) is a new dated pre-registration
committed before its run.

## How to run (agent)

```bash
cd spikes/pack-links
uv run --project ../../server python record.py && git diff --exit-code recorded.json
uv run --project ../../server pytest -q -p no:cacheprovider test_property.py
uv run --project ../../server python measure.py   # writes results/measure-<UTC>.json
```

## Run log

Pre-registration reviewed by deep-reviewer (Fable): round 1 changes (c7722520), round 2 changes (495afee6), round 3
changes (5d65f12f), round 4 **VERDICT: approve** (c37f05c5).

- 2026-12-06T20:13Z, agent, `record.py && git diff --exit-code recorded.json`; `pytest -q -p no:cacheprovider
  test_property.py`; `measure.py` (7ac3484d): **measured pass** for both variants. The run commit is the reviewed
  c37f05c5 plus one commit outside the spike (the SRV-KB spec draft and the mcp dependency); `git diff c37f05c5
  7ac3484d -- spikes/pack-links` is empty, so the harness is the reviewed one (read as the void rule's intent; the
  letter names only README, RESULT.md and results/). recorded.json reproduced exactly; 11 tests passed (property A
  and B, 500 examples each; coverage floors; positive controls; 7 negative controls); `dirty: false`. Coverage
  (`results/property-coverage.json`), A / B: pair_active 480 / 481, approve_with_pair 164 / 156,
  rebuild_active_with_partner 160 / 180, readd_with_partner 129 / 78, rebuild_inactive_then_add 56 / 47,
  non_sharing_pair_active 440 / 428, merge_creates_sharing 58 / 49. Measures in
  `results/measure-20261206T201336Z.json`. Cost $0.00.

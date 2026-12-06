# Spike: pack-links — where a pair link run is stored (ADR-0039 B2, B10)

**Question** (ADR-0039 B2 and B10 `pack-links`; task `S7.spike.pack-links`; plan `docs/plans/finish-v1-2026-12.md`
track A7). A link run for the unordered pair {P, Q} of active base packs is an overlay whose version hashes both
pack ids, their overlays, the approved concept set and the builder version. Where is it stored?

- **Variant A**: in an overlay of the later pack, one overlay per pack holding all its pair runs.
- **Variant B**: in one overlay per pair.

Pre-registered 2026-12-07, before any measured run.

## What is built

Pure Python, no database, no model call, $0. Shipped code never imports it.

- `links.py`: the shared model. A material has base packs, one per parse version. A pack's 12 spans and their
  concept mentions are a pure function of (material, version), and a new version shifts some offsets, so a rebuild
  is a new base pack with different span locators (P2). A pair run follows B4 steps 3–5: blocking by shared
  canonical concept, a symmetric top-m cut (m = 2, cosine stand-in ≥ τ = 0.35), then the link judge, **replayed**
  from `recorded.json` by key (pair input hash, judge@version). A missing key raises; nothing is generated at run
  time. Two approved concept sets: version 2 merges the term concept `t-key` into `con:bip-32` (an alias merge,
  B2 "Concept identity across packs").
- `record.py`: the committed generator of `recorded.json` (3,964 outputs over 8 materials × 3 versions × both
  approved sets). The labels are drawn once from a seeded generator, **not** from a model: the property and the
  counts below depend only on the outputs being fixed and keyed, not on their values.
- `variant_a.py`, `variant_b.py`: the two storage variants with the same operations (`add`, `remove`, `rebuild`,
  `approve`, `links`) and counters (`built` overlays, `rows` link rows written). Both follow B2: runs only for
  pairs sharing a concept; on activation, runs for every active partner that has none; a link is visible only when
  its run is current and both ends are active (P5).

**Data.** The B10 row names Bashir plus two openly licensed sources (BIP texts, Bitcoin Optech topics). None of the
two stage-7 sources is ingested in any database the agent may use (no `reader up`), and the storage question does
not depend on span text, so the three sources are synthetic stand-ins `m0`, `m1`, `m2` with the same structure. This
is a deviation from the B10 row, recorded here and in RESULT.md.

## Arms and metrics

| Metric | How | N | Judged or reported |
| --- | --- | --- | --- |
| Property | `test_property.py`: Hypothesis sequences of 1–40 operations over 8 materials (`add`, `remove`, `rebuild` up to version 3, `approve` 1 or 2); after **every** operation `links()` equals `fresh()`, a fresh build of the same active pack set and approved version | 500 examples per variant, `derandomize=True` | Judged: pass iff all 500 pass |
| Lines of code | `measure.py` `loc`: lines of the variant file holding a code token, docstrings and comments excluded; `links.py` is shared and not counted | 1 per variant | Judged |
| Overlays rebuilt on a pack rebuild | `measure.py`: activate the three sources, rebuild one, count overlays built by that operation; once per source; the mean of the three | 3 per variant | Judged (three sources) |
| Same on eight sources | as above, 8 materials | 8 per variant | Reported |
| Rows written per rebuild; overlays and rows on an approved-set change | `measure.py` | — | Reported |

## Decision rule (ADR-0039 B10, written there before this spike)

1. Both variants must pass the property test. If one fails, the other is picked if it passes; if both fail, no
   variant is picked and the task blocks for the owner.
2. Pick the variant with fewer lines of code, unless the other rebuilds ≥ 30% fewer overlays on a pack rebuild
   (initial value, ADR-0039 B10): then pick the other. "≥ 30% fewer" means mean_other ≤ 0.7 × mean_fewer-loc,
   on the three-source scenario. A tie in lines of code goes to the variant that rebuilds fewer overlays.

**Not run here, and why.** The B10 row's second question (the facet-filter rules `role`, `reliability`, `as_of` and
the current-state rule, measured with the `retrieval-ablation` method) needs three ingested sources with profiles,
the extended evaluation set and graded runs, so a paid evaluation on a running stack. It is not part of this $0
spike; its result is "not measured", the filters stay as SRV-SEARCH ships them (null in every route), and the
question moves to S7.live (phase C of the plan) or a later spike. It does not affect the storage pick.

## Void conditions

- The positive control fails: with all 8 materials active, no link at all (`test_positive_control_links_exist`), so
  the property would be vacuous.
- Fewer than 500 examples ran for a variant (Hypothesis statistics), or the run errors on a missing recorded key.
- `recorded.json` differs from what `record.py` writes at the run commit (checked by re-running `record.py` and
  `git diff --exit-code recorded.json` before the run).
- The measured run's commit is not the pre-registration commit or a later commit touching only README/RESULT.

## Expected outcome (stated before the run)

Both pass. B has fewer lines (about 40 against about 60). A rebuilds 1 overlay per rebuild (the rebuilt pack is
the latest, so all its runs land in its own overlay), B one per partner (2 on three sources), so A rebuilds 50%
fewer and the rule picks **A**. On eight sources the gap grows (A 1, B up to 7). A rewrites every run of the
rebuilt pack's overlay, so its rows per rebuild are not lower than B's.

## Cost

$0: no model call, no network, no container. No ledger row.

## No re-roll

A measured pass or fail is final for this configuration. A changed configuration (m, τ, the universe, the
operations, the LOC rule, N) is a new dated pre-registration committed before its run.

## How to run (agent)

```bash
cd spikes/pack-links
uv run --project ../../server python record.py && git diff --exit-code recorded.json
uv run --project ../../server pytest -q -p no:cacheprovider --hypothesis-show-statistics test_property.py
uv run --project ../../server python measure.py > results/<UTC>.json
```

## Run log

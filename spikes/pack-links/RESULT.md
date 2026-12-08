# pack-links — RESULT

**Pick: Variant A** (a pair link run lives in an overlay of the later pack, one overlay per pack), by ADR-0039
B10's rule as pre-registered in README.md (deep-reviewer round 4 approve, c37f05c5). One measured run,
2026-12-06T20:13Z, commit 7ac3484d (spike files identical to c37f05c5), by the agent; $0.00, no model call.

## Decision rule, line by line

| Rule | Value | Outcome |
| --- | --- | --- |
| 1. Both variants pass the property test (500 examples each, independent reference, storage invariants, coverage floors, controls) | A 500/500, B 500/500; 11 of 11 tests passed; every floor met (lowest margin: B `readd_with_partner` 78 against 19; A `rebuild_inactive_then_add` 56 against 12) | pass |
| 2a. Fewer lines of code | A 61, B 39 (`measure.py` `loc`) | B has fewer |
| 2b. Does the other (A) rebuild ≥ 30% fewer overlays on a pack rebuild (three sources, mean)? | A 1.00 (1, 1, 1), B 2.00 (2, 2, 2); 1.00 ≤ 0.7 × 2.00 = 1.40, i.e. 50% fewer | yes |
| Pick | the exception of 2b applies | **A** |

Source: `results/measure-20261206T201336Z.json` (`dirty: false`), `results/property-coverage.json` (commit
7ac3484d).

## Reported, not judged

| Measure | A | B |
| --- | --- | --- |
| Link rows written per rebuild, three sources (mean) | 28.3 (26, 24, 35) | 28.3 (26, 24, 35) |
| Overlays per rebuild, eight sources | 0.75 (1, 1, 1, 1, 1, 1, 0, 0) | 1.75 (3, 3, 3, 3, 1, 1, 0, 0) |
| Link rows per rebuild, eight sources (mean) | 28.75 | 28.75 |
| Approved-set change (alias merge), three sources: overlays, rows | 2, 39 | 3, 39 |
| Approved-set change, eight sources: overlays, rows | 5, 163 | 11, 163 |

The zero rebuilds on eight sources are m7 (shares no concept) and m6 (shares only under approved set 2, which the
scenario does not switch on). Rows written are equal here because each rebuilt pack's new overlay in A holds
exactly its own new runs: an overlay holds runs only of pairs where its pack was activated later, and the rebuilt
pack is new.

**The other reading of "later"** (the later-added source; a rebuilt pack keeps its material's place), A only:
three sources 1.67 overlays per rebuild (2, 2, 1) and 49.7 rows (65, 49, 35); eight sources 1.375 and 61.1 rows.
Against B's 2.00, 1.67 is 17% fewer, below the 30% bar, so under that reading the rule would pick **B**. The
pre-registered reading (README, "Later") is the pack activated more recently, because a rebuild is a new base pack
(ADR-0039 P2) and every activation is a manifest entry (P4).

## What this shows and what it does not

- The judged overlay counts follow from the construction (A: 1; B: one per sharing partner) and the line counts are
  static; the run confirms them. The evidence that both storage shapes keep the active link set equal to a fresh
  build is the property test with its seven negative controls.
- The line counts compare two toy files. B has no per-pack manifest; B2's manifest shape would need an extension
  for B that the count does not include. A drops other approved versions when it rewrites an overlay and never
  reuses an old overlay version, so an approve 1 → 2 → 1 sequence costs A rebuilds and B none.
- **Synthetic data** (deviation 1): the three sources are stand-ins, not Bashir, BIP texts and Optech topics, and
  the recorded judge outputs are seeded labels, not model output. The pick depends only on the storage shape.
- **Not measured** (deviation 2): the facet-filter (`role`, `reliability`, `as_of`) and current-state rules of the
  same B10 row; they need ingested sources and a paid graded evaluation. Moved to `S7.spike.facet-filters`. The
  filters stay null in every route, as SRV-SEARCH ships them.
- **Not modelled** (deviation 3): a run version's dependency on each pack's profile, vector and concept-evidence
  overlay versions; the SRV-KB pair-run property test (ADR-0039 `verified_by`) must carry a profile switch.
- Out of scope (deviation 4): rollback to an older pack of a material, GC and purge.

## Consequence for SRV-KB

When pair link runs are built (with stage 7's second ingested source and the link judge; SRV-KB defers), a pack's
link runs are stored in one overlay of that pack, holding the runs of every pair in which it was activated later;
a rebuild or a re-activation writes one new overlay for the activated pack. Visibility follows P5 (both ends
active, run current).

## Cost

$0.00: no model call, no network, no container. No ledger row.

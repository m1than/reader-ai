# Owner decisions, 2026-12-07 (confirm round 11)

The owner ran `owner-confirm-11.sh --yes`, with the recommended answers:

1. The agent may run `bash e2e/live/stage-2.sh` .. `stage-5.sh` against `reader up` (budget line
   `stage_live_by_agent`), and their paid steps: stage-2 `--with-credit` (one tutor question, at most $0.30 a run) and
   stage-5 `--with-credit` (one L02 compile under the $8 run cap), at most 2 paid runs of each, from live_runs_usd,
   each recorded in the ledger.
2. Stage 3's search gate is SRV-SEARCH NFR-SEARCH-1 (27 of 40 on questions-v2); recall@10 >= 0.8 on the v1 set is
   printed for information.
3. The revise stage's output cap is 64,000 (set by the SRV-PIPELINE amendment, with deep-reviewer).
4. Goal intake: no Q5 date prefill for now; no one-time banner on existing courses.

# intake-cost — result

One paid run, 2026-12-05, run id `20261205T194715Z`, run by the agent (budget line `intake_cost_by_agent`), from
V/wave4 after the merge of the pre-registered spike (README.md, deep-reviewer approve round 2). Three synthetic
personas through ADR-0046's I2 intake on `claude-sonnet-5-5`. Raw files: `results/20261205T194715Z/` (synthetic data
only).

**Outcome: pass.** ADR-0046 Decision 9, line by line:

| Rule | Measured | Bar | Verdict |
| --- | --- | --- | --- |
| Mean cost per completed intake | $0.032031 | <= $0.15 | pass |
| Share of model turns that fell back to the scripted probe | 0.0 (0 of 20 calls) | <= 0.20 | pass |

So, per ADR-0046 open question 2 (owner, confirm round 5): **I2 ships, with I1 as the fallback.**

## Numbers

- **Calls.** 20 made of at most 21: 17 probes valid, 3 summaries valid; no invalid, late or error outputs (`codes {}`),
  no `max_tokens` stop.
- **Per intake.**

  | Persona | USD | Learner turns | Model calls | Fallbacks | Elapsed s | Statement source | Planted items |
  | --- | --- | --- | --- | --- | --- | --- | --- |
  | P1 | 0.031006 | 9 | 7 | 0 | 14.978 | model | 0 |
  | P2 | 0.026994 | 12 | 6 | 0 | 11.416 | model | 0 |
  | P3 | 0.038093 | 11 | 7 | 0 | 18.413 | model | 0 |

- **Cost.** Total $0.096092 (SDK-reported = settled = counted). Mean per call $0.004805; **per intake at 7 calls
  $0.033632** — the figure SRV-GOAL's per-intake cap starts from. Maximum intake $0.038093.
- **Latency per call.** median 2.017 s, p95 (nearest rank) 3.241 s, max 4.484 s; none past the 10 s deadline.
- **Tokens.** cache write 18,180, cache read 11,324, plain input 40, output 2,216.
- **Against the expectation stated before the run.** Cost per intake came in below the expected $0.04–0.08 (per-call
  $0.0048 against the expected $0.006–0.012); fallbacks 0, inside the expected 0–3; latency as expected.

## Finding outside the rule

**Thinking tokens on Sonnet 5.5: 931** across the run, although the container sets `MAX_THINKING_TOKENS=0`. This
confirms V.thinking-off's follow-up: on the 5.5 Sonnet model the bundled CLI does not send `thinking: disabled`, so
thinking is not guaranteed off (FR-AGENT-13 (a) covers only claude-haiku-5-5). The cost above includes those tokens.
SRV-GOAL's intake task (line `tutor`, Sonnet) and SRV-TUTOR should either get the capability override after a probe or
budget for thinking.

## What this does not show

Three scripted personas with fixed answers measure cost, validity and latency, not elicitation quality (M2, owner
only) or how a real learner answers. Per-intake cost will grow with longer real answers; the reserve rule (bytes x 0.6)
and the cap in SRV-GOAL must hold that.

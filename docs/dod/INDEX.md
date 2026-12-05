# Definition of Done

Commit 2b694a1a. Report exit code 0. FAIL lines in live.log that no operation maps: 0.

| Operation | Gate | Status | functional | security | privacy | a11y | latency | cost | observability | recovery |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| auth.bootstrap — Register the first passkey from a one-time bootstrap link | tracked | MISSING | PASS | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| auth.signin — Sign in with a passkey | tracked | MISSING | PASS | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| auth.signout — Sign out | tracked | MISSING | PASS | PASS | PASS | PASS | MISSING | NA | MISSING | PASS |
| auth.add_passkey — Add another passkey to my account (recent session) | tracked | MISSING | PASS | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| auth.signup — Ask for an account on the sign-up page (handle, display name, passkey); wait for the owner's approval | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| auth.approve — Approve, reject or disable sign-up accounts on the owner's Sign-ups screen | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| material.ingest — Add a material to reader.yaml and ingest it (reader-ingest, confined native converter, import job) | tracked | MISSING | MISSING | MISSING | MISSING | NA | MISSING | NA | MISSING | PASS |
| ingest.setup — Prepare the converter venv and models (reader-ingest --setup) | tracked | MISSING | PASS | PASS | MISSING | NA | MISSING | NA | MISSING | PASS |
| ingest.requeue — Requeue a dead import (reader-ingest --requeue) | tracked | MISSING | PASS | PASS | MISSING | NA | MISSING | NA | PASS | PASS |
| ingest.migrate_citations — Rewrite mutable legacy citations to locators (reader-ingest --migrate-citations) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| material.purge_pack — List a material's packs and purge one (owner) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| material.upload — Upload a PDF in the browser, follow its host-side conversion and indexing, cancel or retry it | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | NA | MISSING | PASS |
| course.plan — Answer the study-time question, preview the plan and its estimate, confirm or re-plan the course | tracked | MISSING | PASS | PASS | PASS | MISSING | MISSING | MISSING | PASS | PASS |
| material.browse — Browse my materials (list, outline, spans of a page) | tracked | MISSING | PASS | PASS | MISSING | NA | MISSING | NA | MISSING | PASS |
| search.query — Search the owner's materials (hybrid dense + full text) | tracked | MISSING | PASS | PASS | MISSING | NA | MISSING | NA | MISSING | PASS |
| search.find — Find and open cards of the owner's materials (owner channel) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | MISSING | PASS | PASS |
| lesson.list — List my lessons | tracked | MISSING | PASS | PASS | MISSING | PASS | MISSING | NA | MISSING | PASS |
| lesson.open — Open a lesson and read it (markdown, math, code, citations, open findings) | tracked | MISSING | PASS | PASS | MISSING | PASS | MISSING | NA | MISSING | PASS |
| cell.run — Run a lab cell | tracked | MISSING | PASS | MISSING | MISSING | PASS | PASS | NA | MISSING | PASS |
| cell.interrupt — Interrupt a running cell | tracked | MISSING | PASS | PASS | PASS | PASS | MISSING | NA | MISSING | PASS |
| cell.reset — Reset the notebook kernel (fresh container) | tracked | MISSING | MISSING | MISSING | PASS | PASS | MISSING | NA | MISSING | PASS |
| cell.run_all — Run all cells of a lesson | tracked | MISSING | PASS | PASS | PASS | PASS | MISSING | NA | MISSING | PASS |
| course.import — Import a course plan (gate G1) | tracked | MISSING | PASS | PASS | MISSING | NA | MISSING | NA | MISSING | PASS |
| lesson.compile — Compile a lesson with agents (draft, fact-check, review, revise, labs, G2 report) | tracked | MISSING | PASS | MISSING | PASS | MISSING | MISSING | MISSING | PASS | PASS |
| lesson.compile_status — Watch a compile run (state, stages, spend) | tracked | MISSING | PASS | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| lesson.compile_resume — Resume a compile run with a dead step | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | MISSING | PASS | PASS |
| lesson.findings — Read open findings and the G2 report of a compiled lesson | tracked | MISSING | PASS | PASS | PASS | PASS | MISSING | NA | MISSING | MISSING |
| tutor.ask — Ask the tutor about the open lesson | tracked | MISSING | PASS | PASS | PASS | PASS | MISSING | MISSING | PASS | PASS |
| tutor.history — Read a tutor answer and my earlier questions on a lesson | tracked | MISSING | PASS | PASS | PASS | PASS | MISSING | NA | PASS | PASS |
| obs.view — Open the traces dashboard and the observability page | tracked | MISSING | PASS | MISSING | MISSING | MISSING | MISSING | NA | PASS | MISSING |
| obs.evaluate — Record a bench result and label a lesson or an answer | tracked | MISSING | PASS | PASS | MISSING | MISSING | MISSING | NA | MISSING | PASS |
| obs.judge — Label judge outputs and start a judge evaluation | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | PASS |
| stack.backup — Back up the stack (reader backup DIR) | tracked | MISSING | MISSING | MISSING | PASS | NA | MISSING | NA | PASS | PASS |
| stack.restore — Restore the stack from a backup (reader restore DIR) | tracked | MISSING | MISSING | PASS | PASS | NA | MISSING | NA | PASS | MISSING |
| stack.up — Start the stack (reader up) | tracked | MISSING | PASS | MISSING | PASS | NA | MISSING | NA | PASS | PASS |
| stack.down — Stop the stack (reader down, reader watcher stop) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| stack.status — Show stack health (reader status, reader watcher status) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| stack.doctor — Check the host setup (reader doctor) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| stack.trust — Trust or untrust the local TLS root (reader trust, reader down --untrust) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | MISSING |
| secrets.set — Store a secret in the Keychain (reader secrets set NAME) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| material.freshness — Check how current a material is and get recommendations for newer sources (estimate, run, read the report) | tracked | MISSING | MISSING | PASS | MISSING | MISSING | MISSING | MISSING | PASS | PASS |
| manage.audit — Read the activity log of management actions (owner, Settings → Data → Activity) | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| manage.course — Manage courses (rename, describe, order, archive, delete and restore; re-plan from a course) | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| manage.lesson — Manage lessons (rename, order, skip, delete, done, revert, notes, bookmarks; cancel a compile and its history) | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| manage.material — Rename, delete (with its courses) and restore a material (owner, Materials page) | tracked | MISSING | MISSING | PASS | MISSING | MISSING | MISSING | NA | PASS | PASS |
| manage.people — Manage people (owner, Settings → People) — list, sign out everywhere, remove a passkey, delete, enable | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| manage.self — My sessions and passkeys (any user, Settings → Account) — list, sign out others, rename, remove | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| manage.settings — Read and override instance settings (owner, Settings → Instance) | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| manage.tutor — Clear my tutor history on a lesson, or one question | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| kb.approve — Approve or reject a lesson's new concepts and prerequisite edges at G2 | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| learner.session — Open a lesson or review session with its re-checks served first, and end it (by the learner or idle) | tracked | MISSING | MISSING | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| learner.answer — Answer graded items and rate recall cards; the server grades, numbers attempts and records how each was served | tracked | MISSING | MISSING | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| learner.dispute — Dispute a diagnosis statement or decline a review route | tracked | MISSING | MISSING | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| learner.delete — Delete my learner data (events, statements, routes and diagnose keys); export and restore the log | tracked | MISSING | MISSING | PASS | PASS | NA | MISSING | NA | PASS | PASS |

## Cost and latency

| Operation | n | p50 ms | p95 ms | Latency budget | Runs | USD max per run | USD mean per run | Cache-read share | Cost budget |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| auth.bootstrap | 0 | – | – | – | 0 | – | – | – | – |
| auth.signin | 0 | – | – | – | 0 | – | – | – | – |
| auth.signout | 0 | – | – | – | 0 | – | – | – | – |
| auth.add_passkey | 0 | – | – | – | 0 | – | – | – | – |
| auth.signup | 0 | – | – | – | 0 | – | – | – | – |
| auth.approve | 0 | – | – | – | 0 | – | – | – | – |
| material.ingest | 0 | – | – | p50 ≤ 6000 ms per page; n ≥ 20; target; ADR-0021 revisit_when ≥ 10 pages/min = 6,000 ms/page (NFR-INGEST-1); measured 15.69–15.85 pages/min confined (spikes/ingest-confine) | 0 | – | – | – | – |
| ingest.setup | 0 | – | – | – | 0 | – | – | – | – |
| ingest.requeue | 0 | – | – | – | 0 | – | – | – | – |
| ingest.migrate_citations | 0 | – | – | – | 0 | – | – | – | – |
| material.purge_pack | 0 | – | – | – | 0 | – | – | – | – |
| material.upload | 0 | – | – | – | 0 | – | – | – | – |
| course.plan | 0 | – | – | p95 ≤ 500 ms; n ≥ 20; target; SRV-PLAN NFR-PLAN-1: preview of a pilot-sized material (935 pages, 494 outline entries) including the suggestion search; a chosen interactive target | 0 | – | – | – | – |
| material.browse | 0 | – | – | – | 0 | – | – | – | – |
| search.query | 0 | – | – | p95 ≤ 30000 ms; n ≥ 40; baseline; SRV-SEARCH query call timeout 30 s (spec/modules/SRV-SEARCH.yaml:141: worst batch of 8 = 13.29 s + query 0.93 s, about 2× margin; spikes/embed-service); a hard deadline, so a baseline, not a target | 0 | – | – | – | – |
| search.find | 0 | – | – | – | 0 | – | – | – | – |
| lesson.list | 0 | – | – | – | 0 | – | – | – | – |
| lesson.open | 0 | – | – | – | 0 | – | – | – | – |
| cell.run | 30 | 17 | 19 | p95 ≤ 500 ms; n ≥ 30; target; NFR-KERNEL-1, roadmap SRV-KERNEL row; reviewer measured 47 ms median, 51 ms p95 over 30 runs direct to the gateway | 0 | – | – | – | – |
| cell.interrupt | 0 | – | – | – | 0 | – | – | – | – |
| cell.reset | 3 | 1824 | 2564 | p95 ≤ 30000 ms; n ≥ 3; baseline; FR-KERNEL-5 reset deadline (a hard deadline, so a baseline); measured 1.12–1.20 s round trips over 3 resets (docs/progress.yaml:541, OPS-SANDBOX) | 0 | – | – | – | – |
| cell.run_all | 0 | – | – | – | 0 | – | – | – | – |
| course.import | 0 | – | – | – | 0 | – | – | – | – |
| lesson.compile | 0 | – | – | p95 ≤ 2700000 ms; n ≥ 1; target; NFR-PIPELINE-1, 45 min per lesson (ADR-0005 / spikes/compile-cost pass criterion); measured 8.3–9.4 min for L02. n_min 1: each sample costs ≈ $2.4–3.0 (structural) | 0 | – | – | – | ≤ $4.350000 per run; n ≥ 1; target; ADR-0005 per-lesson target ($100 for 23 lessons); the SRV-PIPELINE run cap is $8.00 (bounds.run_cap_usd, a declared deviation); measured $2.42–2.97 for L02 |
| lesson.compile_status | 0 | – | – | – | 0 | – | – | – | – |
| lesson.compile_resume | 0 | – | – | – | 0 | – | – | – | ≤ $8.000000 per run; n ≥ 1; baseline; SRV-PIPELINE bounds.run_cap_usd: a resume requeues the dead step of the same run, which keeps its stored cap_usd (FR-PIPELINE-11, FR-AGENT-9); a hard cap, so a baseline |
| lesson.findings | 0 | – | – | – | 0 | – | – | – | – |
| tutor.ask | 0 | – | – | p95 ≤ 30000 ms; n ≥ 20; target; NFR-TUTOR-1 (20 questions on L02, idle worker) | 0 | – | – | – | ≤ $0.300000 per run; n ≥ 20; baseline; SRV-TUTOR bounds.question_cap_usd = 0.30 (derived by VEC-TUTOR-3: attempts_max × worst-case reserve), a hard cap, so a baseline; NFR-TUTOR-2 expects a mean of about $0.048 |
| tutor.history | 0 | – | – | – | 0 | – | – | – | – |
| obs.view | 0 | – | – | – | 0 | – | – | – | – |
| obs.evaluate | 0 | – | – | – | 0 | – | – | – | – |
| obs.judge | 0 | – | – | – | 0 | – | – | – | – |
| stack.backup | 0 | – | – | – | 0 | – | – | – | – |
| stack.restore | 0 | – | – | – | 0 | – | – | – | – |
| stack.up | 0 | – | – | p95 ≤ 180000 ms; n ≥ 1; baseline; FR-CLI-10 health deadline (a hard deadline, so a baseline; NFR-DEPLOY-1 120 s plus initdb) | 0 | – | – | – | – |
| stack.down | 0 | – | – | – | 0 | – | – | – | – |
| stack.status | 0 | – | – | – | 0 | – | – | – | – |
| stack.doctor | 0 | – | – | – | 0 | – | – | – | – |
| stack.trust | 0 | – | – | – | 0 | – | – | – | – |
| secrets.set | 0 | – | – | – | 0 | – | – | – | – |
| material.freshness | 0 | – | – | – | 0 | – | – | – | – |
| manage.audit | 0 | – | – | – | 0 | – | – | – | – |
| manage.course | 0 | – | – | – | 0 | – | – | – | – |
| manage.lesson | 0 | – | – | – | 0 | – | – | – | – |
| manage.material | 0 | – | – | – | 0 | – | – | – | – |
| manage.people | 0 | – | – | – | 0 | – | – | – | – |
| manage.self | 0 | – | – | – | 0 | – | – | – | – |
| manage.settings | 0 | – | – | – | 0 | – | – | – | – |
| manage.tutor | 0 | – | – | – | 0 | – | – | – | – |
| kb.approve | 0 | – | – | – | 0 | – | – | – | – |
| learner.session | 0 | – | – | – | 0 | – | – | – | – |
| learner.answer | 0 | – | – | – | 0 | – | – | – | – |
| learner.dispute | 0 | – | – | – | 0 | – | – | – | – |
| learner.delete | 0 | – | – | – | 0 | – | – | – | – |

## Missing

### auth.bootstrap

- auth.bootstrap × a11y — no axe run on /api/auth/bootstrap (the browser suite scans only / and the lesson page)
- auth.bootstrap × latency — no sourced budget for the bootstrap ceremony; record timings in the live suite

### auth.signin

- auth.signin × a11y — no axe run on /api/auth/signin (the browser suite scans only / and the lesson page)
- auth.signin × latency — no sourced budget for the sign-in ceremony; record timings in the live suite

### auth.signout

- auth.signout × latency — no sourced budget
- auth.signout × observability — no spec requires a log line for sign-out (FR-AUTH-18 covers failures only)

### auth.add_passkey

- auth.add_passkey × a11y — no add-passkey page in the slice (api only); a page and its axe run come with stage 4b
- auth.add_passkey × latency — no sourced budget

### auth.signup

- auth.signup × functional — no live run yet: the owner suite's `signup` step in open mode (FR-AUTH-32 [live])
- auth.signup × a11y — no live axe run on /api/auth/signup (the [browser] axe runs of FR-AUTH-32 are not pages evidence; axe.json has no producer yet)
- auth.signup × latency — no sourced budget for the sign-up ceremony

### auth.approve

- auth.approve × functional — no live run yet: the owner suite's `signup` step approves and rejects through the screen in open mode
- auth.approve × a11y — no live axe run on /signups (the [browser] axe runs of FR-ACCOUNTS-5 are not pages evidence; axe.json has no producer yet)
- auth.approve × latency — no sourced budget

### material.ingest

- material.ingest × functional — no evidence in this run for item FR-INGEST-1
- material.ingest × functional — no evidence in this run for item FR-INGEST-5
- material.ingest × functional — no evidence in this run for item FR-INGEST-7
- material.ingest × functional — no evidence in this run for item FR-INGEST-8
- material.ingest × functional — no evidence in this run for item VEC-INGEST-2
- material.ingest × functional — no evidence in this run for item VEC-INGEST-3
- material.ingest × security — no evidence in this run for item INV-INGEST-4
- material.ingest × privacy — no evidence in this run for item INV-INGEST-5
- material.ingest × latency — no evidence in this run for budget latency
- material.ingest × observability — no evidence in this run for item FR-INGEST-5

### ingest.setup

- ingest.setup × privacy — no canary check for the setup step's output
- ingest.setup × latency — no sourced budget (a multi-GB download, network dependent)
- ingest.setup × observability — no spec requires a log line for setup

### ingest.requeue

- ingest.requeue × privacy — no evidence in this run for item INV-INGEST-5
- ingest.requeue × latency — no sourced budget

### ingest.migrate_citations

- ingest.migrate_citations × latency — no sourced budget

### material.purge_pack

- material.purge_pack × latency — no sourced budget

### material.upload

- material.upload × functional — no evidence in this run for item FR-INGEST-18
- material.upload × functional — no evidence in this run for item VEC-INGEST-6
- material.upload × functional — no evidence in this run for item VEC-INGEST-7
- material.upload × security — no evidence in this run for item FR-DEPLOY-14
- material.upload × security — no evidence in this run for item FR-INGEST-22
- material.upload × security — no evidence in this run for item INV-INGEST-4
- material.upload × security — no evidence in this run for item INV-INGEST-8
- material.upload × privacy — no evidence in this run for item FR-INGEST-24
- material.upload × privacy — no evidence in this run for item INV-INGEST-5
- material.upload × a11y — axe runs on /import in the [browser] test (WEB-IMPORT FR-IMPORT-9, e2e/web/import/upload.spec.ts at 1280, 1024 and 390 px), but no live pages evidence of /import is produced yet
- material.upload × latency — no sourced budget for upload and pickup; conversion keeps material.ingest's 6,000 ms/page target, not yet measured under the watcher; fetch throughput is an ADR-0029 hypothesis that the [live] exact-cap case records
- material.upload × observability — no evidence in this run for item FR-INGEST-24

### course.plan

- course.plan × a11y — no evidence in this run for page /import
- course.plan × latency — no evidence in this run for budget latency
- course.plan × cost — the estimate (FR-PLAN-8, VEC-PLAN-2) scales one measured lesson and is not a bound; confirm with compile_first spends under SRV-PIPELINE's $8.00 cap and the live check never sets it, so no spend through this operation is measured yet

### material.browse

- material.browse × privacy — canary: span text never reaches api logs (INV-INGEST-5's [db] test reads a spans page that does not hold the canary span; a read of that span's page under caplog is needed)
- material.browse × latency — no sourced budget
- material.browse × observability — no spec requires a log line for material reads

### search.query

- search.query × privacy — no evidence in this run for item INV-SEARCH-5
- search.query × latency — no evidence in this run for budget latency
- search.query × observability — FR-SEARCH-8 requires the line; no test asserts it is emitted

### search.find

- search.find × latency — NFR-SEARCH-7 (find p95 ≤ 2,500 ms on the live stack) is a paid bench, still proposed
- search.find × cost — per request capped by owner_judge_run_cap_usd (FR-SEARCH-28); no daily judge budget for the mcp line until SRV-MCP (kl_open_points 5)

### lesson.list

- lesson.list × privacy — canary: lesson titles and text never reach api logs
- lesson.list × latency — no sourced budget (NFR-UI-1 bounds bundle bytes, not time)
- lesson.list × observability — no spec requires a log line for lesson reads

### lesson.open

- lesson.open × privacy — canary: lesson cell text never reaches api logs
- lesson.open × latency — no sourced budget for time to first render of a lesson
- lesson.open × observability — no spec requires a log line for lesson reads

### cell.run

- cell.run × security — no evidence in this run for item INV-SANDBOX-1
- cell.run × security — no evidence in this run for item INV-SANDBOX-4
- cell.run × privacy — no evidence in this run for item INV-SANDBOX-2
- cell.run × observability — no spec requires a log line for this kernel action (INV-KERNEL-6 limits what kernel logs may hold: a privacy item)

### cell.interrupt

- cell.interrupt × latency — no sourced budget for interrupt-to-idle
- cell.interrupt × observability — no spec requires a log line for this kernel action (INV-KERNEL-6 limits what kernel logs may hold: a privacy item)

### cell.reset

- cell.reset × functional — no evidence in this run for item FR-SANDBOX-9
- cell.reset × security — no evidence in this run for item INV-SANDBOX-5
- cell.reset × security — no evidence in this run for item INV-SANDBOX-6
- cell.reset × latency — no evidence in this run for item FR-SANDBOX-9
- cell.reset × observability — no spec requires a log line for this kernel action (INV-KERNEL-6 limits what kernel logs may hold: a privacy item)

### cell.run_all

- cell.run_all × latency — no sourced budget (bounded per cell by FR-KERNEL-10's 60 s timeout)
- cell.run_all × observability — no spec requires a log line for this kernel action (INV-KERNEL-6 limits what kernel logs may hold: a privacy item)

### course.import

- course.import × privacy — canary: course titles never reach api logs
- course.import × latency — no sourced budget
- course.import × observability — no spec requires a log line for course import

### lesson.compile

- lesson.compile × security — no evidence in this run for item INV-AGENT-1
- lesson.compile × a11y — axe runs on the Compile confirm only in the [browser] spec against the test server (e2e/web/ui/compile.spec.ts, 1280/1024/390); not yet in the live ui step
- lesson.compile × latency — no evidence in this run for budget latency
- lesson.compile × cost — no evidence in this run for budget cost

### lesson.compile_status

- lesson.compile_status × a11y — axe runs on the list's compile states only in the [browser] spec against the test server (e2e/web/ui/compile.spec.ts); not yet in the live ui step
- lesson.compile_status × latency — no sourced budget

### lesson.compile_resume

- lesson.compile_resume × latency — no sourced budget
- lesson.compile_resume × cost — no evidence in this run for budget cost

### lesson.findings

- lesson.findings × latency — no sourced budget
- lesson.findings × observability — no spec requires a log line for reading the G2 report
- lesson.findings × recovery — no test asserts the status routes' answer while the G2 report is absent (run running, stalled or stage_failed: g2 null, FR-PIPELINE-11)

### tutor.ask

- tutor.ask × latency — no evidence in this run for budget latency
- tutor.ask × cost — no evidence in this run for budget cost

### tutor.history

- tutor.history × latency — no sourced budget

### obs.view

- obs.view × security — no evidence in this run for item INV-OBS-5
- obs.view × privacy — no evidence in this run for item INV-OBS-2
- obs.view × a11y — no evidence in this run for page /observability
- obs.view × latency — no sourced budget
- obs.view × recovery — no evidence in this run for item FR-OBS-11

### obs.evaluate

- obs.evaluate × privacy — no evidence in this run for item INV-OBS-2
- obs.evaluate × a11y — no page-level a11y check for the label and upload controls yet
- obs.evaluate × latency — no sourced budget
- obs.evaluate × observability — no spec requires a log line for an upload or a label

### obs.judge

- obs.judge × functional — no evidence in this run for item FR-OBS-39
- obs.judge × security — no evidence in this run for item FR-OBS-39
- obs.judge × privacy — no evidence in this run for item INV-OBS-2
- obs.judge × a11y — the WEB-MANAGE judge tab (FR-MANAGE-6, paired) is not built yet
- obs.judge × latency — no sourced budget
- obs.judge × cost — the eval cap budgets.eval_usd_per_run is set from judge-gate's measured run cost
- obs.judge × observability — no spec requires a log line for a judge label or an eval start

### stack.backup

- stack.backup × functional — live label 'stage-1: reader backup' runs only under --drill, disabled until S1.OPS-CLI-restore-seed
- stack.backup × security — live label 'stage-1: backup files are 0600' runs only under --drill (disabled)
- stack.backup × latency — no sourced budget (FR-CLI-17 bounds pg_dump at 600 s, a hard deadline)

### stack.restore

- stack.restore × functional — drill labels (restore onto a fresh stack, restored passkey) disabled until S1.OPS-CLI-restore-seed
- stack.restore × latency — no sourced budget (FR-CLI-18 bounds pg_restore at 600 s, a hard deadline)
- stack.restore × recovery — the backup-restore drill is disabled until S1.OPS-CLI-restore-seed

### stack.up

- stack.up × security — no evidence in this run for item FR-DEPLOY-9
- stack.up × latency — no evidence in this run for budget latency

### stack.down

- stack.down × latency — no sourced budget (watcher SIGKILL at 15 s is the only bound)

### stack.status

- stack.status × latency — no sourced budget

### stack.doctor

- stack.doctor × latency — no sourced budget

### stack.trust

- stack.trust × latency — no sourced budget (owner-interactive)
- stack.trust × recovery — no live check of untrust verification (owner-run, ADR-0024)

### secrets.set

- secrets.set × latency — no sourced budget (owner-interactive)

### material.freshness

- material.freshness × functional — the live check FR-FRESH-14 has not run (owner, READER_LIVE=1, about $0.27 of budget.test_budget_usd)
- material.freshness × privacy — INV-FRESH-1's [agent] check (every body agent-proxy forwards to the stub during stage (b)) is not written; the plan and gate parts are
- material.freshness × a11y — no axe.json pages evidence for the freshness card (WEB-FRESH FR-FRESHUI-7's [browser] axe runs are not pages evidence)
- material.freshness × latency — no sourced budget; the job timeouts are timeouts, not latency targets
- material.freshness × cost — no measured cost per check yet (FR-FRESH-14 not run); estimate ≈ $0.27, run cap $1.00, daily cap $2.00

### manage.audit

- manage.audit × functional — no live run yet: the `manage` live step reads the audit after its course actions
- manage.audit × a11y — no axe.json pages evidence for /settings (WEB-MANAGE FR-MANAGE-8)
- manage.audit × latency — no sourced budget

### manage.course

- manage.course × functional — no live run yet: the `manage` live step works on a scratch course of its own
- manage.course × a11y — no axe.json pages evidence for the course management pages (WEB-MANAGE)
- manage.course × latency — no sourced budget

### manage.lesson

- manage.lesson × functional — no live run yet: the `manage` live step works on a scratch course of its own
- manage.lesson × a11y — no axe.json pages evidence for the lesson management pages (WEB-MANAGE)
- manage.lesson × latency — no sourced budget

### manage.material

- manage.material × functional — no live run yet: the `manage` live step works on a scratch course of its own
- manage.material × privacy — no test asserts that a renamed title or a confirm text never reaches a log line
- manage.material × a11y — no axe.json pages evidence for the Materials page (WEB-MANAGE)
- manage.material × latency — no sourced budget

### manage.people

- manage.people × functional — no live run yet: the `manage` live step
- manage.people × a11y — no axe.json pages evidence for /settings (WEB-MANAGE FR-MANAGE-8)
- manage.people × latency — no sourced budget

### manage.self

- manage.self × functional — no live run yet: the `manage` live step
- manage.self × a11y — no axe.json pages evidence for /settings (WEB-MANAGE FR-MANAGE-8)
- manage.self × latency — no sourced budget

### manage.settings

- manage.settings × functional — no live run yet: the `manage` live step
- manage.settings × a11y — no axe.json pages evidence for /settings (WEB-MANAGE FR-MANAGE-8)
- manage.settings × latency — no sourced budget

### manage.tutor

- manage.tutor × functional — no live run yet: the `manage` live step
- manage.tutor × a11y — no axe.json pages evidence for the Ask panel's clear control (WEB-MANAGE)
- manage.tutor × latency — no sourced budget

### kb.approve

- kb.approve × functional — no live run yet (the prerequisites stage that proposes batches is SRV-PIPELINE Rework row 4)
- kb.approve × a11y — no evidence in this run for page /concepts
- kb.approve × latency — no sourced budget

### learner.session

- learner.session × functional — no live run yet (e2e/live/stage-6.sh)
- learner.session × latency — no sourced budget

### learner.answer

- learner.answer × functional — no live run yet (e2e/live/stage-6.sh)
- learner.answer × latency — no sourced budget

### learner.dispute

- learner.dispute × functional — no live run yet (e2e/live/stage-6.sh)
- learner.dispute × latency — no sourced budget

### learner.delete

- learner.delete × functional — no live run yet (e2e/live/stage-6.sh); the archive wiring is SRV-EXPORT's
- learner.delete × latency — no sourced budget

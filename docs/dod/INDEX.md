# Definition of Done

Commit 4738901a. Report exit code 0. FAIL lines in live.log that no operation maps: 0.

| Operation | Gate | Status | functional | security | privacy | a11y | latency | cost | observability | recovery |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| auth.bootstrap — Register the first passkey from a one-time bootstrap link | tracked | MISSING | PASS | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| auth.signin — Sign in with a passkey | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| auth.signout — Sign out | tracked | MISSING | MISSING | PASS | PASS | PASS | MISSING | NA | PASS | MISSING |
| auth.add_passkey — Add another passkey to my account (recent session) | tracked | MISSING | PASS | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| auth.signup — Ask for an account on the sign-up page (handle, display name, passkey); wait for the owner's approval | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| auth.approve — Approve, reject or disable sign-up accounts on the owner's Sign-ups screen | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | NA | PASS | MISSING |
| material.ingest — Add a material to reader.yaml and ingest it (reader-ingest, confined native converter, import job) | tracked | MISSING | MISSING | MISSING | MISSING | NA | MISSING | NA | MISSING | PASS |
| ingest.setup — Prepare the converter venv and models (reader-ingest --setup) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| ingest.requeue — Requeue a dead import (reader-ingest --requeue) | tracked | MISSING | PASS | PASS | MISSING | NA | MISSING | NA | PASS | PASS |
| ingest.migrate_citations — Rewrite mutable legacy citations to locators (reader-ingest --migrate-citations) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| material.purge_pack — List a material's packs and purge one (owner) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| material.upload — Upload a PDF in the browser, follow its host-side conversion and indexing, cancel or retry it | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | NA | MISSING | MISSING |
| course.plan — Answer the study-time question, preview the plan and its estimate, confirm or re-plan the course | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | MISSING | PASS | MISSING |
| material.browse — Browse my materials (list, outline, spans of a page) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| search.query — Search the owner's materials (hybrid dense + full text) | tracked | MISSING | PASS | PASS | MISSING | NA | MISSING | NA | PASS | PASS |
| search.find — Find and open cards of the owner's materials (owner channel) | tracked | MISSING | PASS | PASS | PASS | MISSING | MISSING | MISSING | PASS | PASS |
| lesson.list — List my lessons | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | MISSING |
| lesson.open — Open a lesson and read it (markdown, math, code, citations, open findings) | tracked | MISSING | MISSING | MISSING | PASS | MISSING | MISSING | NA | PASS | MISSING |
| cell.run — Run a lab cell | tracked | MISSING | MISSING | MISSING | MISSING | PASS | PASS | NA | PASS | MISSING |
| cell.interrupt — Interrupt a running cell | tracked | MISSING | MISSING | PASS | PASS | PASS | MISSING | NA | PASS | MISSING |
| cell.reset — Reset the notebook kernel (fresh container) | tracked | MISSING | MISSING | MISSING | PASS | PASS | MISSING | NA | PASS | PASS |
| cell.run_all — Run all cells of a lesson | tracked | MISSING | MISSING | PASS | PASS | PASS | MISSING | NA | PASS | MISSING |
| course.import — Import a course plan (gate G1) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| lesson.compile — Compile a lesson with agents (draft, fact-check, review, revise, labs, G2 report) | tracked | MISSING | MISSING | MISSING | PASS | MISSING | MISSING | MISSING | PASS | PASS |
| lesson.compile_status — Watch a compile run (state, stages, spend) | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| lesson.compile_resume — Resume a compile run with a dead step | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | MISSING | PASS | PASS |
| lesson.findings — Read open findings and the G2 report of a compiled lesson | tracked | MISSING | MISSING | PASS | PASS | PASS | MISSING | NA | PASS | MISSING |
| tutor.ask — Ask the tutor about the open lesson | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | MISSING | PASS | PASS |
| tutor.history — Read a tutor answer and my earlier questions on a lesson | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| obs.view — Open the traces dashboard and the observability page | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | NA | PASS | MISSING |
| obs.evaluate — Record a bench result and label a lesson or an answer | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | NA | MISSING | PASS |
| obs.judge — Label judge outputs and start a judge evaluation | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | PASS |
| stack.backup — Back up the stack (reader backup DIR) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| stack.restore — Restore the stack from a backup (reader restore DIR) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| stack.up — Start the stack (reader up) | tracked | MISSING | PASS | MISSING | PASS | NA | MISSING | NA | PASS | PASS |
| stack.down — Stop the stack (reader down, reader watcher stop) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| stack.status — Show stack health (reader status, reader watcher status) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| stack.doctor — Check the host setup (reader doctor) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| stack.trust — Trust or untrust the local TLS root (reader trust, reader down --untrust) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | MISSING |
| secrets.set — Store a secret in the Keychain (reader secrets set NAME) | tracked | MISSING | PASS | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| material.freshness — Check how current a material is and get recommendations for newer sources (estimate, run, read the report) | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | PASS | PASS |
| manage.audit — Read the activity log of management actions (owner, Settings → Data → Activity) | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| manage.course — Manage courses (rename, describe, order, archive, delete and restore; re-plan from a course) | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| manage.lesson — Manage lessons (rename, order, skip, delete, done, revert, notes, bookmarks; cancel a compile and its history) | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| manage.material — Rename, delete (with its courses) and restore a material (owner, Materials page) | tracked | MISSING | MISSING | PASS | MISSING | MISSING | MISSING | NA | PASS | PASS |
| manage.people — Manage people (owner, Settings → People) — list, sign out everywhere, remove a passkey, delete, enable | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| manage.self — My sessions and passkeys (any user, Settings → Account) — list, sign out others, rename, remove | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| manage.settings — Read and override instance settings (owner, Settings → Instance) | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| manage.tutor — Clear my tutor history on a lesson, or one question | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| kb.approve — Approve or reject a lesson's new concepts and prerequisite edges at G2 | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | NA | PASS | PASS |
| kb.browse — Browse one's knowledge base — the sector map, a sector, a finding, the book turned around | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | NA | MISSING | PASS |
| kb.write — Add a sector, write a finding with citations, link findings or sectors | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| kb.review — Review proposed findings — accept or reject; see orphaned findings | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | NA | PASS | PASS |
| mcp.tokens — Issue, list and revoke personal access tokens for MCP | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| mcp.call — An agent reads and proposes through MCP (brain_map, find, open, propose) over /mcp or stdio | tracked | MISSING | MISSING | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| goal.intake — State one's goal for a course in the structured intake (I2 with the I1 fallback) and approve it | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | MISSING | PASS | PASS |
| goal.manage — Read, edit, re-confirm, withdraw, export or delete one's goal for a course | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| learner.session — Open a lesson or review session with its re-checks served first, and end it (by the learner or idle) | tracked | MISSING | MISSING | PASS | PASS | PASS | MISSING | NA | PASS | PASS |
| learner.answer — Answer graded items and rate recall cards; the server grades, numbers attempts and records how each was served | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| learner.dispute — Dispute a diagnosis statement or decline a review route | tracked | MISSING | MISSING | PASS | PASS | PASS | MISSING | NA | PASS | PASS |
| learner.delete — Delete my learner data (events, statements, routes and diagnose keys); export and restore the log | tracked | MISSING | MISSING | PASS | PASS | NA | MISSING | NA | PASS | PASS |
| course.sector_proposal — Propose, read and decide the sector taxonomy of a course (G1) | tracked | MISSING | MISSING | MISSING | PASS | MISSING | MISSING | MISSING | MISSING | MISSING |
| lesson.publish — Publish a waiting G2 run as the lesson's revision (owner only, no override) | tracked | MISSING | MISSING | MISSING | PASS | MISSING | MISSING | NA | MISSING | MISSING |
| lesson.costs — Read one lesson's compile and sector costs from the ledger | tracked | MISSING | MISSING | MISSING | PASS | NA | MISSING | NA | MISSING | MISSING |
| recall.review — See today's due recall cards and the next one, see every rated card's due day, and set the course's target retention | tracked | MISSING | MISSING | PASS | PASS | PASS | MISSING | NA | PASS | PASS |
| habit.intention — Set or read my study intention for a course | tracked | MISSING | PASS | PASS | PASS | PASS | MISSING | NA | PASS | PASS |
| habit.track — See my study plan, tracker and habit metrics, record my first action, or delete habit data | tracked | MISSING | PASS | PASS | PASS | PASS | MISSING | NA | PASS | PASS |
| export.download — Download all my own data as the open archive (zip with a sha256 manifest) and re-import it elsewhere | tracked | MISSING | MISSING | PASS | PASS | MISSING | MISSING | NA | PASS | PASS |
| notify.test — Send myself a test notification on my linked channel | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | NA | MISSING | MISSING |
| notify.channels — See, link, unlink and set my notification channels, quiet hours and event filter | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | NA | MISSING | MISSING |
| events.stream — Receive my events live over the event stream | tracked | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | NA | MISSING | MISSING |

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
| cell.run | 30 | 17 | 18 | p95 ≤ 500 ms; n ≥ 30; target; NFR-KERNEL-1, roadmap SRV-KERNEL row; reviewer measured 47 ms median, 51 ms p95 over 30 runs direct to the gateway | 0 | – | – | – | – |
| cell.interrupt | 0 | – | – | – | 0 | – | – | – | – |
| cell.reset | 3 | 2636 | 2998 | p95 ≤ 30000 ms; n ≥ 3; baseline; FR-KERNEL-5 reset deadline (a hard deadline, so a baseline); measured 1.12–1.20 s round trips over 3 resets (docs/progress.yaml:541, OPS-SANDBOX) | 0 | – | – | – | – |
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
| kb.browse | 0 | – | – | – | 0 | – | – | – | – |
| kb.write | 0 | – | – | – | 0 | – | – | – | – |
| kb.review | 0 | – | – | – | 0 | – | – | – | – |
| mcp.tokens | 0 | – | – | – | 0 | – | – | – | – |
| mcp.call | 0 | – | – | – | 0 | – | – | – | – |
| goal.intake | 0 | – | – | – | 0 | – | – | – | – |
| goal.manage | 0 | – | – | – | 0 | – | – | – | – |
| learner.session | 0 | – | – | – | 0 | – | – | – | – |
| learner.answer | 0 | – | – | – | 0 | – | – | – | – |
| learner.dispute | 0 | – | – | – | 0 | – | – | – | – |
| learner.delete | 0 | – | – | – | 0 | – | – | – | – |
| course.sector_proposal | 0 | – | – | – | 0 | – | – | – | – |
| lesson.publish | 0 | – | – | – | 0 | – | – | – | – |
| lesson.costs | 0 | – | – | – | 0 | – | – | – | – |
| recall.review | 0 | – | – | – | 0 | – | – | – | – |
| habit.intention | 0 | – | – | – | 0 | – | – | – | – |
| habit.track | 0 | – | – | – | 0 | – | – | – | – |
| export.download | 0 | – | – | – | 0 | – | – | – | – |
| notify.test | 0 | – | – | – | 0 | – | – | – | – |
| notify.channels | 0 | – | – | – | 0 | – | – | – | – |
| events.stream | 0 | – | – | – | 0 | – | – | – | – |

## Missing

### auth.bootstrap

- auth.bootstrap × a11y — no axe run on /api/auth/bootstrap (the browser suite scans only / and the lesson page)
- auth.bootstrap × latency — no sourced budget for the bootstrap ceremony; record timings in the live suite

### auth.signin

- auth.signin × functional — no evidence in this run for item FR-UI-5
- auth.signin × a11y — no axe run on /api/auth/signin (the browser suite scans only / and the lesson page)
- auth.signin × latency — no sourced budget for the sign-in ceremony; record timings in the live suite

### auth.signout

- auth.signout × functional — no evidence in this run for item FR-UI-5
- auth.signout × latency — no sourced budget
- auth.signout × recovery — no evidence in this run for item FR-UI-7

### auth.add_passkey

- auth.add_passkey × a11y — no add-passkey page in the slice (api only); a page and its axe run come with stage 4b
- auth.add_passkey × latency — no sourced budget

### auth.signup

- auth.signup × functional — no live run yet: the owner suite's `signup` step in open mode (FR-AUTH-32 [live])
- auth.signup × a11y — no live axe run on /api/auth/signup (the [browser] axe runs of FR-AUTH-32 are not pages evidence; axe.json has no producer yet)
- auth.signup × latency — no sourced budget for the sign-up ceremony

### auth.approve

- auth.approve × functional — no evidence in this run for item FR-ACCOUNTS-1
- auth.approve × functional — no evidence in this run for item FR-ACCOUNTS-2
- auth.approve × functional — no evidence in this run for item FR-ACCOUNTS-3
- auth.approve × functional — no evidence in this run for item FR-ACCOUNTS-4
- auth.approve × functional — no evidence in this run for item FR-ACCOUNTS-5
- auth.approve × functional — no evidence in this run for item FR-UI-14
- auth.approve × functional — no evidence in this run for item VEC-ACCOUNTS-1
- auth.approve × functional — no live run yet: the owner suite's `signup` step approves and rejects through the screen in open mode
- auth.approve × security — no evidence in this run for item INV-ACCOUNTS-1
- auth.approve × privacy — no evidence in this run for item INV-ACCOUNTS-2
- auth.approve × a11y — no live axe run on /signups (the [browser] axe runs of FR-ACCOUNTS-5 are not pages evidence; axe.json has no producer yet)
- auth.approve × latency — no sourced budget
- auth.approve × recovery — no evidence in this run for item FR-ACCOUNTS-2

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

- ingest.setup × latency — no sourced budget (a multi-GB download, network dependent)

### ingest.requeue

- ingest.requeue × privacy — no evidence in this run for item INV-INGEST-5
- ingest.requeue × latency — no sourced budget

### ingest.migrate_citations

- ingest.migrate_citations × latency — no sourced budget

### material.purge_pack

- material.purge_pack × latency — no sourced budget

### material.upload

- material.upload × functional — no evidence in this run for item FR-IMPORT-1
- material.upload × functional — no evidence in this run for item FR-IMPORT-2
- material.upload × functional — no evidence in this run for item FR-IMPORT-3
- material.upload × functional — no evidence in this run for item FR-INGEST-18
- material.upload × functional — no evidence in this run for item FR-UI-13
- material.upload × functional — no evidence in this run for item VEC-INGEST-6
- material.upload × functional — no evidence in this run for item VEC-INGEST-7
- material.upload × security — no evidence in this run for item FR-DEPLOY-14
- material.upload × security — no evidence in this run for item FR-INGEST-22
- material.upload × security — no evidence in this run for item INV-IMPORT-1
- material.upload × security — no evidence in this run for item INV-INGEST-4
- material.upload × security — no evidence in this run for item INV-INGEST-8
- material.upload × privacy — no evidence in this run for item FR-IMPORT-7
- material.upload × privacy — no evidence in this run for item FR-INGEST-24
- material.upload × privacy — no evidence in this run for item INV-INGEST-5
- material.upload × a11y — axe runs on /import in the [browser] test (WEB-IMPORT FR-IMPORT-9, e2e/web/import/upload.spec.ts at 1280, 1024 and 390 px), but no live pages evidence of /import is produced yet
- material.upload × latency — no sourced budget for upload and pickup; conversion keeps material.ingest's 6,000 ms/page target, not yet measured under the watcher; fetch throughput is an ADR-0029 hypothesis that the [live] exact-cap case records
- material.upload × observability — no evidence in this run for item FR-INGEST-24
- material.upload × recovery — no evidence in this run for item INV-IMPORT-2

### course.plan

- course.plan × functional — no evidence in this run for item FR-IMPORT-4
- course.plan × functional — no evidence in this run for item FR-IMPORT-5
- course.plan × functional — no evidence in this run for item FR-IMPORT-6
- course.plan × functional — no evidence in this run for item FR-IMPORT-8
- course.plan × functional — no evidence in this run for item FR-UI-12
- course.plan × a11y — no evidence in this run for page /import
- course.plan × latency — no evidence in this run for budget latency
- course.plan × cost — the estimate (FR-PLAN-8, VEC-PLAN-2) scales one measured lesson and is not a bound; confirm with compile_first spends under SRV-PIPELINE's $8.00 cap and the live check never sets it, so no spend through this operation is measured yet
- course.plan × recovery — no evidence in this run for item FR-IMPORT-6

### material.browse

- material.browse × latency — no sourced budget

### search.query

- search.query × privacy — no evidence in this run for item INV-SEARCH-5
- search.query × latency — no evidence in this run for budget latency

### search.find

- search.find × a11y — no evidence in this run for page /knowledge/findings/{finding_id}
- search.find × latency — NFR-SEARCH-7 (find p95 ≤ 2,500 ms on the live stack) is a paid bench, still proposed
- search.find × cost — per request capped by owner_judge_run_cap_usd (FR-SEARCH-28); no daily judge budget for the mcp line until SRV-MCP (kl_open_points 5)

### lesson.list

- lesson.list × functional — no evidence in this run for item FR-UI-6
- lesson.list × functional — no evidence in this run for item VEC-UI-2
- lesson.list × a11y — no evidence in this run for item INV-UI-1
- lesson.list × latency — no sourced budget (NFR-UI-1 bounds bundle bytes, not time)
- lesson.list × recovery — no evidence in this run for item FR-UI-6

### lesson.open

- lesson.open × functional — no evidence in this run for item FR-NOTEBOOK-1
- lesson.open × functional — no evidence in this run for item FR-NOTEBOOK-2
- lesson.open × functional — no evidence in this run for item FR-NOTEBOOK-3
- lesson.open × functional — no evidence in this run for item FR-RENDER-1
- lesson.open × functional — no evidence in this run for item FR-RENDER-2
- lesson.open × functional — no evidence in this run for item FR-RENDER-3
- lesson.open × functional — no evidence in this run for item FR-RENDER-4
- lesson.open × functional — no evidence in this run for item VEC-NOTEBOOK-1
- lesson.open × security — no evidence in this run for item INV-NOTEBOOK-2
- lesson.open × security — no evidence in this run for item INV-RENDER-1
- lesson.open × security — no evidence in this run for item INV-RENDER-2
- lesson.open × security — no evidence in this run for item INV-UI-2
- lesson.open × security — no evidence in this run for item INV-UI-4
- lesson.open × a11y — no evidence in this run for item INV-UI-1
- lesson.open × latency — no sourced budget for time to first render of a lesson
- lesson.open × recovery — no evidence in this run for item FR-NOTEBOOK-1

### cell.run

- cell.run × functional — no evidence in this run for item FR-NOTEBOOK-4
- cell.run × functional — no evidence in this run for item FR-NOTEBOOK-5
- cell.run × functional — no evidence in this run for item FR-NOTEBOOK-6
- cell.run × security — no evidence in this run for item INV-SANDBOX-1
- cell.run × security — no evidence in this run for item INV-SANDBOX-4
- cell.run × privacy — no evidence in this run for item INV-SANDBOX-2
- cell.run × recovery — no evidence in this run for item FR-NOTEBOOK-8
- cell.run × recovery — no evidence in this run for item INV-NOTEBOOK-1

### cell.interrupt

- cell.interrupt × functional — no evidence in this run for item FR-NOTEBOOK-7
- cell.interrupt × latency — no sourced budget for interrupt-to-idle
- cell.interrupt × recovery — no evidence in this run for item FR-NOTEBOOK-8

### cell.reset

- cell.reset × functional — no evidence in this run for item FR-NOTEBOOK-7
- cell.reset × functional — no evidence in this run for item FR-SANDBOX-9
- cell.reset × security — no evidence in this run for item INV-SANDBOX-5
- cell.reset × security — no evidence in this run for item INV-SANDBOX-6
- cell.reset × latency — no evidence in this run for item FR-SANDBOX-9

### cell.run_all

- cell.run_all × functional — no evidence in this run for item FR-NOTEBOOK-5
- cell.run_all × latency — no sourced budget (bounded per cell by FR-KERNEL-10's 60 s timeout)
- cell.run_all × recovery — no evidence in this run for item FR-NOTEBOOK-5
- cell.run_all × recovery — no evidence in this run for item INV-NOTEBOOK-1

### course.import

- course.import × latency — no sourced budget

### lesson.compile

- lesson.compile × functional — no evidence in this run for item FR-UI-15
- lesson.compile × security — no evidence in this run for item INV-AGENT-1
- lesson.compile × a11y — axe runs on the Compile confirm only in the [browser] spec against the test server (e2e/web/ui/compile.spec.ts, 1280/1024/390); not yet in the live ui step
- lesson.compile × latency — no evidence in this run for budget latency
- lesson.compile × cost — no evidence in this run for budget cost

### lesson.compile_status

- lesson.compile_status × functional — no evidence in this run for item FR-NOTEBOOK-12
- lesson.compile_status × functional — no evidence in this run for item FR-UI-15
- lesson.compile_status × a11y — axe runs on the list's compile states only in the [browser] spec against the test server (e2e/web/ui/compile.spec.ts); not yet in the live ui step
- lesson.compile_status × latency — no sourced budget

### lesson.compile_resume

- lesson.compile_resume × latency — no sourced budget
- lesson.compile_resume × cost — no evidence in this run for budget cost

### lesson.findings

- lesson.findings × functional — no evidence in this run for item FR-NOTEBOOK-3
- lesson.findings × latency — no sourced budget
- lesson.findings × recovery — no evidence in this run for item FR-NOTEBOOK-1

### tutor.ask

- tutor.ask × functional — no evidence in this run for item FR-TUTOR-11
- tutor.ask × functional — no evidence in this run for item FR-TUTOR-8
- tutor.ask × a11y — no evidence in this run for item FR-TUTOR-11
- tutor.ask × latency — no evidence in this run for budget latency
- tutor.ask × cost — no evidence in this run for budget cost

### tutor.history

- tutor.history × functional — no evidence in this run for item FR-TUTOR-11
- tutor.history × a11y — no evidence in this run for item FR-TUTOR-11
- tutor.history × latency — no sourced budget

### obs.view

- obs.view × functional — no evidence in this run for item FR-OBS-10
- obs.view × functional — no evidence in this run for item FR-UI-18
- obs.view × security — no evidence in this run for item INV-OBS-5
- obs.view × privacy — no evidence in this run for item INV-OBS-2
- obs.view × a11y — no evidence in this run for item FR-UI-18
- obs.view × a11y — no evidence in this run for page /observability
- obs.view × latency — no sourced budget
- obs.view × recovery — no evidence in this run for item FR-OBS-11

### obs.evaluate

- obs.evaluate × functional — no evidence in this run for item FR-OBS-23
- obs.evaluate × functional — no evidence in this run for item FR-OBS-24
- obs.evaluate × security — no evidence in this run for item FR-OBS-23
- obs.evaluate × security — no evidence in this run for item FR-OBS-24
- obs.evaluate × privacy — no evidence in this run for item INV-OBS-2
- obs.evaluate × a11y — no page-level a11y check for the label and upload controls yet
- obs.evaluate × latency — no sourced budget
- obs.evaluate × observability — no spec requires a log line for an upload or a label

### obs.judge

- obs.judge × functional — no evidence in this run for item FR-OBS-24
- obs.judge × functional — no evidence in this run for item FR-OBS-39
- obs.judge × security — no evidence in this run for item FR-OBS-39
- obs.judge × privacy — no evidence in this run for item INV-OBS-2
- obs.judge × a11y — the WEB-MANAGE judge tab (FR-MANAGE-6, paired) is not built yet
- obs.judge × latency — no sourced budget
- obs.judge × cost — the eval cap budgets.eval_usd_per_run is set from judge-gate's measured run cost
- obs.judge × observability — no spec requires a log line for a judge label or an eval start

### stack.backup

- stack.backup × latency — no sourced budget (FR-CLI-17 bounds pg_dump at 600 s, a hard deadline)

### stack.restore

- stack.restore × latency — no sourced budget (FR-CLI-18 bounds pg_restore at 600 s, a hard deadline)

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

- material.freshness × functional — no evidence in this run for item FR-FRESHUI-1
- material.freshness × functional — no evidence in this run for item FR-FRESHUI-2
- material.freshness × functional — no evidence in this run for item FR-FRESHUI-3
- material.freshness × functional — no evidence in this run for item FR-FRESHUI-4
- material.freshness × functional — no evidence in this run for item FR-FRESHUI-5
- material.freshness × functional — no evidence in this run for item FR-FRESHUI-6
- material.freshness × functional — no evidence in this run for item FR-FRESHUI-8
- material.freshness × functional — no evidence in this run for item VEC-FRESHUI-1
- material.freshness × functional — the live check FR-FRESH-14 has not run (owner, READER_LIVE=1, about $0.27 of budget.test_budget_usd)
- material.freshness × security — no evidence in this run for item INV-FRESHUI-1
- material.freshness × security — no evidence in this run for item INV-FRESHUI-2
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

- kb.approve × functional — no evidence in this run for item FR-KBUI-1
- kb.approve × functional — no evidence in this run for item FR-KBUI-2
- kb.approve × functional — no evidence in this run for item FR-KBUI-3
- kb.approve × functional — no live run yet (the prerequisites stage that proposes batches is SRV-PIPELINE Rework row 4)
- kb.approve × security — no evidence in this run for item INV-KBUI-1
- kb.approve × privacy — no evidence in this run for item INV-KBUI-2
- kb.approve × a11y — no evidence in this run for page /concepts
- kb.approve × latency — no sourced budget

### kb.browse

- kb.browse × functional — no evidence in this run for item FR-KBUI-11
- kb.browse × functional — no evidence in this run for item FR-KBUI-12
- kb.browse × functional — no evidence in this run for item FR-KBUI-14
- kb.browse × functional — no evidence in this run for item FR-KBUI-5
- kb.browse × functional — no evidence in this run for item FR-KBUI-6
- kb.browse × functional — no evidence in this run for item FR-KBUI-7
- kb.browse × functional — no evidence in this run for item FR-KBUI-9
- kb.browse × functional — no evidence in this run for item VEC-KBUI-2
- kb.browse × functional — no live run yet (WEB-KB's screens and stage 7's live check, plan tracks B3 and B5)
- kb.browse × security — no evidence in this run for item INV-KBUI-3
- kb.browse × security — no evidence in this run for item INV-KBUI-5
- kb.browse × privacy — no evidence in this run for item INV-KBUI-4
- kb.browse × a11y — live axe.json evidence for these pages follows (WEB-KB defers it, as for /concepts)
- kb.browse × a11y — no evidence in this run for page /knowledge
- kb.browse × a11y — no evidence in this run for page /knowledge/book
- kb.browse × a11y — no evidence in this run for page /knowledge/book/{material}
- kb.browse × a11y — no evidence in this run for page /knowledge/findings/{finding_id}
- kb.browse × a11y — no evidence in this run for page /knowledge/sectors/{sector_id}
- kb.browse × latency — no sourced budget; the read cost of liveness is to be recorded (SRV-KB defers_r2)
- kb.browse × observability — reads log nothing in this revision; the writes' log lines are kb.write's and kb.review's

### kb.write

- kb.write × functional — no live run yet (stage 7's live check, plan track B5)
- kb.write × a11y — no page: WEB-KB revision_b3 adds no write control (plan track B3)
- kb.write × latency — no sourced budget

### kb.review

- kb.review × functional — no evidence in this run for item FR-KBUI-11
- kb.review × functional — no evidence in this run for item FR-KBUI-12
- kb.review × functional — no evidence in this run for item FR-KBUI-8
- kb.review × functional — no live run yet (stage 7's live check, plan track B5)
- kb.review × security — no evidence in this run for item INV-KBUI-3
- kb.review × security — no evidence in this run for item INV-KBUI-5
- kb.review × privacy — no evidence in this run for item INV-KBUI-4
- kb.review × a11y — live axe.json evidence for this page follows (WEB-KB defers it, as for /concepts)
- kb.review × a11y — no evidence in this run for page /knowledge/review
- kb.review × latency — no sourced budget

### mcp.tokens

- mcp.tokens × functional — no live run yet (stage 7's live check, plan track B5); no screen yet (plan phase B)
- mcp.tokens × a11y — no page yet: the token screen lands with plan phase B
- mcp.tokens × latency — no sourced budget

### mcp.call

- mcp.call × functional — no live run yet: stage 7's MCP live check (claude mcp add, a raw tools/call, stdio; plan track B5)
- mcp.call × latency — no sourced budget; MCP find latency is unmeasured (embed unreachable from the mcp service, SRV-MCP defers)

### goal.intake

- goal.intake × functional — no live run yet (the stage-6 live check; until ADR-0046 Rework row 4 every intake call is refused and the intake runs as I1)
- goal.intake × a11y — the intake screens are specified in SRV-GOAL's row-3 web revision
- goal.intake × latency — no sourced budget (spikes/intake-cost measured p95 3.2 s per call; the deadline is 10 s)
- goal.intake × cost — no measurement over the owner's intakes yet (NFR-GOAL-1)

### goal.manage

- goal.manage × functional — no live run yet (the stage-6 live check; the archive wiring of export is SRV-EXPORT's, Rework row 11)
- goal.manage × a11y — the goal page is specified in SRV-GOAL's row-3 web revision
- goal.manage × latency — no sourced budget

### learner.session

- learner.session × functional — no live run yet (e2e/live/stage-6.sh)
- learner.session × latency — no sourced budget

### learner.answer

- learner.answer × functional — no live run yet (e2e/live/stage-6.sh)
- learner.answer × a11y — no evidence in this run for page /review/{route_id}
- learner.answer × latency — no sourced budget

### learner.dispute

- learner.dispute × functional — no live run yet (e2e/live/stage-6.sh)
- learner.dispute × latency — no sourced budget

### learner.delete

- learner.delete × functional — no live run yet (e2e/live/stage-6.sh); the archive wiring is SRV-EXPORT's
- learner.delete × latency — no sourced budget

### course.sector_proposal

- course.sector_proposal × functional — SRV-PIPELINE gates revision (FR-PIPELINE-34, -35, -41) is proposed, not yet promoted; no live check (the G1 screen is WEB-AUTHORING's)
- course.sector_proposal × security — SRV-PIPELINE gates revision (FR-PIPELINE-35) is proposed, not yet promoted
- course.sector_proposal × a11y — the G1 screen (WEB-AUTHORING FR-AUTHORING-14) has no axe.json pages evidence yet
- course.sector_proposal × latency — no sourced budget
- course.sector_proposal × cost — the sector proposal's cost is unmeasured (FR-PIPELINE-34 and its defers: a measurement)
- course.sector_proposal × observability — SRV-PIPELINE gates revision (FR-PIPELINE-34, -35) is proposed, not yet promoted
- course.sector_proposal × recovery — SRV-PIPELINE gates revision (FR-PIPELINE-38, -39) is proposed, not yet promoted

### lesson.publish

- lesson.publish × functional — SRV-PIPELINE gates revision (FR-PIPELINE-36, -40) is proposed, not yet promoted; no live check (the G2 screen is WEB-AUTHORING's)
- lesson.publish × security — SRV-PIPELINE gates revision (FR-PIPELINE-36) is proposed, not yet promoted
- lesson.publish × a11y — the G2 screen (WEB-AUTHORING FR-AUTHORING-14) has no axe.json pages evidence yet
- lesson.publish × latency — no sourced budget
- lesson.publish × observability — SRV-PIPELINE gates revision (FR-PIPELINE-36) is proposed, not yet promoted
- lesson.publish × recovery — SRV-PIPELINE gates revision (FR-PIPELINE-36) is proposed, not yet promoted

### lesson.costs

- lesson.costs × functional — SRV-PIPELINE gates revision (FR-PIPELINE-37, -42) is proposed, not yet promoted; no live check
- lesson.costs × security — SRV-PIPELINE gates revision (FR-PIPELINE-37) is proposed, not yet promoted
- lesson.costs × latency — no sourced budget
- lesson.costs × observability — SRV-PIPELINE gates revision (FR-PIPELINE-37) is proposed, not yet promoted
- lesson.costs × recovery — a read with no failure path to define; the gates revision (FR-PIPELINE-37) is proposed

### recall.review

- recall.review × functional — no live run yet (e2e/live/stage-6.sh, phase B5)
- recall.review × latency — no sourced budget

### habit.intention

- habit.intention × latency — no sourced budget

### habit.track

- habit.track × latency — no sourced budget

### export.download

- export.download × functional — no live run yet (e2e/live/stage-7.sh, export part)
- export.download × a11y — no evidence in this run for item FR-KBUI-10
- export.download × a11y — no evidence in this run for page /settings
- export.download × latency — no sourced budget

### notify.test

- notify.test × functional — no live run yet (the stage-2 Telegram step)
- notify.test × security — no security item traced to the test notification yet
- notify.test × privacy — no privacy item traced to the test notification yet
- notify.test × a11y — the settings page is WEB-NOTIFY's, not yet specified
- notify.test × latency — no sourced budget
- notify.test × observability — no observability item traced to the test notification yet
- notify.test × recovery — retry and exhaustion are traced by the pump tests only

### notify.channels

- notify.channels × functional — no live run yet (the stage-2 Telegram step)
- notify.channels × security — no security item traced to the channel routes yet
- notify.channels × privacy — the chat id and the link token are kept out of the settings body by tests only
- notify.channels × a11y — the settings page is WEB-NOTIFY's, not yet specified
- notify.channels × latency — no sourced budget
- notify.channels × observability — no observability item traced to the channel routes yet
- notify.channels × recovery — the link-expiry and unlink paths are traced by the database tests, not yet by a live run

### events.stream

- events.stream × functional — no live run yet (the stage-2 live check)
- events.stream × security — no security item of its own yet
- events.stream × privacy — no privacy item of its own yet
- events.stream × a11y — the live update is consumed by the settings page, not yet specified
- events.stream × latency — NFR-EVENTS-1 is measured by its own spike, not yet sourced as a budget
- events.stream × observability — no observability item traced to the stream yet
- events.stream × recovery — the reconnect path is traced by the SSE tests only

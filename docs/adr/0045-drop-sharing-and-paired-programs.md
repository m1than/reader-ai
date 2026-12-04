---
id: ADR-0045
title: Sharing, roles for other people, paired study and teaching programs leave the product (stage 8 removed; ADR-0016 to be rejected)
status: proposed            # proposed -> accepted | rejected; accepted -> superseded. Only the owner raises status (hook H3)
date: 2026-12-04
verified_by: "proposed: trace-check green with no task, spec `paths` or roadmap stage naming SRV-SHARE or WEB-COHORT as work to do; after V.drop-sharing-cleanup, `git grep -nE 'kernel-pair|sb-pair|fwd-pair'` over deploy/, server/, spec/, sandbox/ and e2e/ finds only refusal cases (a name that must be rejected, such as `kernel-token-kernel-pair-1`); OPS-DEPLOY's VEC-DEPLOY-2 and VEC-DEPLOY-4, OPS-CLI's VEC-CLI-3 (delivery plan) and VEC-CLI-5 (runtime-B kernel plan) list no pair kernel; the SRV-AUTH data model has no `invitations` table"
revisit_when: "The owner asks again for any capability in Decision 1 (a course or page shown to another person, a role on someone else's course, a joint session or a cohort): that needs a new ADR, not a revival of ADR-0016"
supersedes: []
amends: [ADR-0001, ADR-0002, ADR-0003, ADR-0004, ADR-0005, ADR-0006, ADR-0008, ADR-0010, ADR-0011, ADR-0012, ADR-0013, ADR-0015, ADR-0017, ADR-0022, ADR-0025, ADR-0031, ADR-0032, ADR-0039, ADR-0042]
---

## Context

Owner decision, 2026-12-04, in the session: «Давай отсюда уберем совместную учебу, лишнее точно» ("let's remove joint study from here, it is definitely superfluous"). The subject is roadmap stage 8, "Sharing and paired programs": SRV-SHARE, WEB-COHORT and the S8.live check.

What that stage carried:

- [ADR-0016](0016-sharing-and-paired-programs.md), `proposed` since 2026-11-20 and never accepted: a role matrix per course (viewer, learner, mentor, editor, owner), invitation links with a role and an expiry, read-only pages shared by link, cohorts with a progress board, pair sessions on one kernel with one chat, partner check-ins, and a teaching mode for mentors.
- [ADR-0002](0002-product-scope.md) (`proposed`) lists "Sharing, roles, paired programs" in the v1 scope.

What exists of it today (`main` at 04f0a1d7, the base of this change):

- **Nothing user-facing.** There is no `server/src/reader/share/`, no `web/src/cohort/`, no route, no screen and no live check. The DoD index (`spec/fixtures/OPS-DOD/operations.yaml`) registers no sharing operation.
- **Groundwork that only sharing uses:**
  - the static Compose service `kernel-pair-1` on its own network `sb-pair-1`, the bounded pair pool of ADR-0022. It is in deploy/compose.yaml, in OPS-DEPLOY, OPS-CLI, OPS-SANDBOX and SRV-KERNEL, in their fixtures and tests, and in `reader.cli.kernelvm` (`KERNEL_NAME`, `POOL`) and the kernel-token name pattern of `reader.cli.stack`. Under ADR-0042's runtime B it also gets a VM, a forwarder `fwd-pair-1` and a token;
  - the stub table `invitations` (SRV-AUTH, migration `0001_auth`). No route uses it; the account delete path removes its rows;
  - `sharing.invitations: false` in deploy/reader.example.yaml, a key nothing reads.
- **Text that defers to stage 8**: spec comments ("until SRV-SHARE"), out-of-scope lists, `adr:` lists that name ADR-0016, FR-SEARCH-22's "course roles" for what the code fills with the account role (`owner` or `learner`), and sentences in 19 other ADRs, listed in Amends.

Who can hold a course today: only the owner. The ingest, plan, pipeline and knowledge-base routes are owner-only (SRV-INGEST FR-INGEST-15, whose stated reason is "sharing is deferred"; `reader.plan.routes`, `reader.pipeline.routes`, `reader.kb.routes`). A configured `users[]` learner or an approved sign-up account reads only its own courses, and it has none. ADR-0031 accepted that empty list "before stage 8" (its Decision 7 and Resolved question 5); stage 8 was the only planned way for a non-owner account to get content.

## Options

| Option | Gives | Costs (numbers) |
| --- | --- | --- |
| **A. Remove the capability; amend by delta; clean up once accepted** | The scope matches the owner's decision; one service, one network and one table fewer to run, test and reason about | This ADR, one pointer line in each of 19 ADRs, and a cleanup of about 45 files (Rework) after acceptance |
| B. Keep ADR-0016 and stage 8, postponed to v2 | No edits now | The pair kernel and its network stay in every Compose render, reachability fixture and runtime-B plan; specs keep deferring to a stage the owner called superfluous |
| C. Remove the whole multi-user surface (sign-up and approval too) | One account, no auth surface beyond the owner | Reverses ADR-0031, an accepted owner decision of 2026-11-23 the owner did not revisit; deletes built and tested code (SRV-AUTH FR-AUTH-23..32, WEB-ACCOUNTS) |

## Decision

**1. Out of scope:**
- sharing a course, lesson, finding, lab or page with another person, by invitation or by link;
- roles on another person's course (viewer, learner, mentor, editor) and invitation links;
- paired study and teaching programs: cohorts, progress boards, pair sessions on one kernel and one chat, partner check-ins, mentor views and assignments.

Roadmap stage 8 is removed, and with it the specs SRV-SHARE and WEB-COHORT and the live check `e2e/live/stage-8.sh`.

**2. ADR-0016 is to be rejected.** The owner sets its status to `rejected` (H3) when he accepts this ADR. ADR-0016's Context gets a pointer line now. Its sentences that later ADRs relied on are amended below; nothing in ADR-0016 survives in another form.

**3. What stays, and what that means:**
- **Accounts other than the owner's.** ADR-0031 (open sign-up with owner approval) was its own owner decision of 2026-11-23, and it rejected ADR-0016's invitation model (its option B). As a decision it does not depend on sharing, so this ADR leaves it unchanged. **Its effect changes:** with stage 8 gone, a non-owner account, configured or signed up, can never hold a course in v1. It can sign in, manage its passkeys and sessions, and see an empty lesson list. Granting it a provider does not help: the routes that create a course are owner-only, and an approved sign-up handle cannot also be a `users[]` handle (ADR-0031 Decision 5 stops the api with `handle_taken_by_signup`). Open question 2 puts the choice to the owner; this ADR does not make it.
- **The `sharing` section of reader.yaml keeps its name**, holding only `signup`. Renaming it to, say, `auth.signup` would touch accepted ADR-0031 and ADR-0036, SRV-AUTH, SRV-CONFIG, WEB-MANAGE, the audit allow-list and the example config, for no behaviour change.
- **Owner isolation** (INV-SEARCH-1, every `owner_id`) and ADR-0005's credential invariant (a request runs only on the credentials of the user it is attributed to) stay. Other accounts, MCP clients and judge calls still need them.
- **The account role on the `find` caller** (`Caller.roles`, SRV-SEARCH FR-SEARCH-8, INV-SEARCH-4) stays. It is part of the request hash; only FR-SEARCH-22's words "course roles" become "account role".
- **The `personal-use` licence and ADR-0039 B8's per-channel table** stay, with its "entitled caller" rule: the pack's owner, or a user who has attached their own copy of the same sha256. Source text leaves its owner by two paths, both governed by that table: MCP, and the instance owner's judge and evaluation reads over another user's traces (`judge.eval.*`, entitlement checked against the payer; SRV-OBS FR-OBS-41). Only the sharing path goes.
- **Per-user kernels** (`kernel-user-<handle>`), `kernel-verify` and `kernel-agent` stay as ADR-0022 and ADR-0042 fix them. ADR-0022's one-principal-per-container rule, the lease and the reset between principals are unchanged; they apply to `kernel-verify` and `kernel-agent`.
- **Research notes and plans** (docs/research/*, docs/plans/*) are dated records and are not edited.

**4. In force once accepted.** Until the owner accepts this ADR, nothing in the code, the config or an approved spec changes. The roadmap, docs/architecture.md, README.md and docs/progress.yaml record the owner's decision now (A4): it is his direct instruction, so stage 8 is marked removed rather than "once accepted", and its tasks are kept, blocked, as the trace.

## Rejected options — why (numbers)

- **B. Postpone.** It contradicts the owner's words ("лишнее точно", "definitely superfluous"). It keeps 1 Compose service, 1 network and 1 table, which appear in at least 15 approved spec items (Rework rows 1–4), for a capability with 0 lines built.
- **C. Remove sign-up too.** The owner named joint study, not accounts. ADR-0031 is accepted, and SRV-AUTH FR-AUTH-23..32 and WEB-ACCOUNTS FR-ACCOUNTS-1..5 are built. Removing them needs its own owner decision; Open question 2 asks for it.

## Consequences

- **Easier:** one kernel service fewer in every mode. ADR-0042's declared set is 4 kernel services for one user (`kernel-verify`, `kernel-agent`, `kernel-pair-1`, one `kernel-user-<handle>`; ADR-0042 rule 5, VEC-DEPLOY-4, VEC-SANDBOX-2), so runtime B plans 4 VMs, 4 forwarders and 4 tokens; without the pair kernel, 3 of each. The api's only kernel route is to user kernels. The reachability matrix of VEC-DEPLOY-2 loses one service and all its pairs.
- **The kernel-microvm measurement stands as run.** ADR-0042 rule 5 bounded the footprint of 4 kernel services; 3 are a subset of what was measured, so the result is not re-run and the pre-registered rule is not re-rolled.
- **Simpler specs:** no "until SRV-SHARE" scopes. Owner isolation is the permanent scope of search, lessons, tutor and the knowledge base, not an interim one.
- **Non-owner accounts hold no course in v1** (Decision 3).
- **Forbidden:** serving one user's course, lesson, finding, pack or source text to another user, except through the two paths ADR-0039 B8 already governs (MCP under the MCP row; the payer's judge and evaluation reads under the entitled-caller rule). A request for more is a new ADR (`revisit_when`).
- **Not affected:** ADR-0039 B4's *link runs per pair of packs*, ADR-0044's `principle_pair` cell kind, and "paired" as a statistical term or as "a paired spec change". These use "pair" in another sense.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0001 (proposed) | Tracks, `product` | "what a learner, mentor or owner can do" | "what a learner or owner can do" | No mentor role (Decision 1) |
| ADR-0002 (proposed) | Context, the bullet "An MCP connector … sharing; paired study and teaching programs" | Sharing and paired programs are owner inputs | The MCP connector only; sharing and paired programs were removed by the owner on 2026-12-04 | Owner decision |
| ADR-0002 | Scope (v1) | Row "Sharing, roles, paired programs — 0016" | Row removed; the scope has 9 capabilities | Decision 1 |
| ADR-0002 | Non-goals (v1) | "Real-time collaborative editing … Pair sessions share execution and chat, not simultaneous text editing (ADR-0016)" | The first sentence stays; the second is dropped. A new non-goal: sharing courses or pages with other people, per-course roles, invitations, paired study and teaching programs, cohorts and pair sessions (ADR-0045) | Decision 1 |
| ADR-0002 | Options and Rejected options | Counts out of 10 v1 capabilities; "sharing" among what the JupyterLab extension and `%cc` lack | Out of 9 capabilities: the JupyterLab extension gives 2 of 9, `%cc` 1 of 9; sharing is no longer a criterion. The decision is unchanged | The scope table lost a row |
| ADR-0003 (proposed) | Options, Pyodide row; Rejected, Pyodide | "no shared execution for pair sessions (ADR-0016)"; "pair sessions on one shared kernel are impossible" | Both clauses dropped. Pyodide stays rejected on Python only and the pilot's Rust labs | No pair sessions |
| ADR-0004 (proposed) | Rejected, MyST | "… and pair sessions lose the shared output history" | Clause dropped; MyST stays rejected because it stores 0 outputs | No pair sessions |
| ADR-0005 (proposed) | Context, the sharing constraint; Decision, the invariant; Resolved question 2 | Sharing and paired programs must never route another person's requests through the owner's subscription; "a shared course, a pair session or an MCP call never borrows another user's credentials"; an invited person without a provider is read-only (ADR-0016) | The invariant stays, stated over what remains: "another account's request, a judge call or an MCP call never borrows another user's credentials". The sharing constraint lapses. Resolved question 2 keeps "every agent action runs on the credentials of the person it acts for"; its invited person and read-only access lapse | The invariant still binds other accounts, judges and MCP |
| ADR-0006 (proposed) | Context, load profile | "single owner plus a few partners" | "a single owner; other accounts hold no course in v1 (ADR-0045 Decision 3)"; the rate estimate (below 1 job/s) is unchanged | No study partners |
| ADR-0008 (proposed) | Decision 4 | "`personal-use` material is never exposed through sharing or MCP (ADR-0015, ADR-0016)" | "… never exposed beyond ADR-0039 B8's per-channel table (MCP row; the payer's judge and evaluation reads)" | Sharing was one of the paths; the other two remain |
| ADR-0008 | Options, PyMuPDF4LLM row; Rejected, PyMuPDF4LLM / Marker | "served to partners over a network"; "reader-ai is served over a network to study partners (ADR-0016)" | "… served over a network to other accounts (ADR-0031) and, in v2, to paying users (ADR-0017)"; the copyleft argument and the decision are unchanged | The network-use clause still applies |
| ADR-0010 (proposed) | The four laws, Attractive; Notifications | "paired programs as 'a culture where the behavior is normal' (ADR-0016)"; notifier event `partner_checkin` ("a partner's check-in") | Both dropped. The engaging first artefact and the identity line stay; the event list is `daily_cue, missed_day, gate_waiting, budget_warning` | No cohorts or partners |
| ADR-0011 (proposed) | Decision, `reader.yaml` contents | "… sectors, and sharing defaults" | "… sectors, and the sign-up mode (`sharing.signup`, ADR-0031)"; the section keeps its name (Decision 3) | Only `signup` remains in `sharing` |
| ADR-0012 (proposed) | Authentication; the pointer note on declared kernel services | "Others join by invitation link (ADR-0016)"; `kernel-pair-1..N` among the generated kernel services | Accounts come from `users[]` or from sign-up with owner approval (ADR-0031); there are no invitation links. The declared set has no pair pool | Decision 1 |
| ADR-0013 (proposed) | Context; components | "shared views" among what must render; `CohortBoard` among the product components | Both dropped | No cohorts, nothing shared |
| ADR-0015 (proposed) | Access | "Every result is filtered by the caller's course roles (ADR-0016)" | "Every result is scoped to the caller's own data (owner isolation, INV-SEARCH-1)" | No course roles |
| ADR-0017 (proposed) | Plans table, row "Pages shared with people outside the platform"; export, `materials/` row; v1 foundation, Accounts | Read-only for the recipient on every plan; "Material shared with them under `personal-use` is listed by title and sha256"; "v1 stays invitation-only on the owner's Mac" | The plans row is removed; the `materials/` row holds only files this user uploaded; v1 accounts come from `users[]` or approved sign-up (ADR-0031), never from invitations | Nothing is shared with a user |
| ADR-0022 (accepted) | Decision, declared kernel services; shared services; isolation invariant | `kernel-pair-1..N`: a bounded pair pool (ADR-0016), N from config, default 1; "each `kernel-pair-*` serve exactly one … session"; "a session waits when the pool is exhausted" | No pair pool. The declared set is `kernel-<user>`, `kernel-verify`, `kernel-agent`; the shared-services rule names `kernel-verify` and `kernel-agent`; a run waits while one of those two is held | Decision 1 |
| ADR-0022 | Decision, Routes | "the api relay reaches `kernel-<user>` and `kernel-pair-*`" | "the api relay reaches `kernel-<user>`" | No pair kernel; the same row as ADR-0025 rule 5 below |
| ADR-0022 | Decision, Memory budget | "The expected count is the owner plus a few partners" | "The expected count is the owner's kernel plus one per other configured user" | No partners |
| ADR-0022 | `verified_by` | "api relay → kernel-<user>, kernel-pair-*"; "a session waits when the pair pool is exhausted"; "on a shared service (kernel-verify, kernel-agent, kernel-pair-*)" | "api relay → kernel-<user>"; the pair-pool wait is dropped; "on a shared service (kernel-verify, kernel-agent)" | No pair pool |
| ADR-0025 (accepted) | Decision rule 5, routes | "the api relay reaches `kernel-<user>` and `kernel-pair-*` (ADR-0022)" | "the api relay reaches `kernel-<user>`" | No pair kernel |
| ADR-0031 (accepted) | `revisit_when`; Decision 7 (Cost); Resolved question 5; Rejected option B | Clause "SRV-SHARE (stage 8) gives approved learners access to shared courses"; "Until SRV-SHARE (stage 8) shares courses, an approved learner signs in to an empty lesson list"; "An approved learner before stage 8 signs in to an empty lesson list: acceptable"; option B "stays the stage-8 path for those [course roles]" | The `revisit_when` clause is dropped, since it can no longer fire. An approved account signs in to an empty lesson list in v1, permanently, not until stage 8 (Decision 3); whether that is still acceptable is Open question 2. Option B is kept for the record without a stage-8 path. The rest of ADR-0031 is unchanged | Decision 3 |
| ADR-0032 (accepted) | `revisit_when` | "a second user needs the dashboard (ADR-0016/0017)" | "… (ADR-0017)" | ADR-0016 leaves |
| ADR-0039 (accepted) | P10 | "A shared course gives its members role-filtered read access to the course owner's packs (ADR-0016) … until SRV-SHARE specifies course reads" | "Scope: one manifest per user; owner isolation (INV-SEARCH-1) is permanent; no `find` or `open` read spans two users' manifests; the payer's judge reads are B8's" | No course reads |
| ADR-0039 | B1, the navigation walk; B5, the MCP row | The walk test runs "with a course member"; MCP routing by "Caller's course roles" | The walk runs with a second user who has no own copy; MCP results are scoped to the caller's own data | No course roles |
| ADR-0039 | B8, invariants 1 and 2; "Entitled caller"; the per-channel table's MCP row; the cross-user test | Results filtered by course roles (ADR-0015, ADR-0016); "Text leaves its owner on two paths: MCP, and sharing (a course member's tutor or pipeline job …)"; "(ADR-0016)" after the own-copy rule, and "including a course member reading the owner's packs"; MCP row "who reads it": "Any agent with `kb:read` and course roles; a course member without their own copy"; the cross-user test "is listed as a required test of the SRV-SHARE spec" | Results are scoped to the caller's own manifest. Text leaves its owner on two paths, both under the table: MCP, and the payer's judge and evaluation reads (`judge.eval.*`, as B8 already says). The entitled-caller rule stays word for word except the "(ADR-0016)" cite and the course-member examples. MCP row: "any agent with `kb:read`; any caller who is not entitled". The cross-user test stays in SRV-SEARCH as an owner-isolation regression test (INV-SEARCH-12) | Decision 3 |
| ADR-0039 | Amends, the ADR-0015 row | `brain/v1` "keeps role filtering" | `brain/v1` keeps owner scoping | No course roles |
| ADR-0042 (accepted) | Context, "Today"; Decision, Reach | `kernel-pair-1` among the kernel services; forwarders on `sb-pair-1`; "api to user and pair kernels" | No pair kernel, no `sb-pair-1`; "api to user kernels". A one-user plan has 3 kernel VMs, forwarders and tokens, not 4 | No pair kernel |
| ADR-0042 | Decision, rule 5 and its void clause | "the declared set of 4 kernel services"; "a 4-kernel footprint" | Unchanged as run: the measurement covered 4 services, and 3 are a subset; nothing is re-run or re-rolled | Consequences |

ADR-0016 is not amended: Decision 2 proposes it for rejection, and its pointer line says so. Whatever the table does not name stays in force (A2). Mentions of ADR-0016 in other parts of these ADRs that decide nothing, such as option tables kept for the record, are read through this table.

## Rework (A8)

Done by the task `V.drop-sharing-cleanup`, only after the owner accepts this ADR. Approved specs change together with their tests (H2).

| Order | Artifact | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | OPS-DEPLOY; deploy/compose.yaml | Drop the `kernel-pair-1` service, the `sb-pair-1` network and the api's membership in it; fixtures `reachability.yaml` and `cli-override-b.example.yaml` lose every pair-kernel and `fwd-pair-1` row; tests `test_compose_kernels.py`, `test_compose_networks.py`, `test_compose_render.py`, `test_kernel_fwd.py` | 60–120 | FR-DEPLOY-1, FR-DEPLOY-3, FR-DEPLOY-18, INV-DEPLOY-4, VEC-DEPLOY-2, VEC-DEPLOY-4 |
| 2 | OPS-CLI; `reader.cli.kernelvm`, `reader.cli.stack` | `KERNEL_NAME` and `POOL` lose `pair-1`; the kernel-token name pattern has three forms, and `kernel-token-kernel-pair-1` joins the refused names; fixtures `delivery-plan.yaml` (VEC-CLI-3, read by `test_stack.py`) and `kernel-plan-b.yaml` (VEC-CLI-5, read by `server/tests/sandbox/vm_support.py`; port pairs renumbered or the pair's left unused, decided in the spec); tests `test_kernelvm.py`, `test_runtime_b.py` (the four-form name check). Coordinates with `V.kernel-runtime-b` (blocked), which builds on these plans | 60–120 | FR-CLI-5, FR-CLI-6, FR-CLI-26, VEC-CLI-3, VEC-CLI-5 |
| 3 | OPS-SANDBOX | Scope note, INV-SANDBOX-7 and VEC-SANDBOX-2 without the pair kernel; probe `dns-other-kernel` without it; `test_invariants.py`, `test_vm_token.py`, `test_worker_lanes_live.py`; `test_vm_bench.py` benches a kernel that remains (a user kernel) instead of `kernel-pair-1` | 30–60 | INV-SANDBOX-7, VEC-SANDBOX-2 |
| 4 | SRV-KERNEL | Drop the stage-8 out-of-scope item; FR-KERNEL-1 and VEC-KERNEL-3 name the pool as `kernel-verify`, `kernel-agent`; `naming.yaml`'s `pair-1` handle row keeps its point (a handle never reaches a pool service) against `kernel-verify` | 10–30 | FR-KERNEL-1, VEC-KERNEL-3 |
| 5 | SRV-AUTH | A migration drops `invitations`; the data model, the out-of-scope comments and the `adr:` list lose it and ADR-0016; `reader.auth.manage.OWN_TABLES` and the account delete lose the table; tests `test_auth_db.py` (the table-exists assertion), `test_manage_db.py` (the delete case), `test_auth_config.py` (the `{ invitations: false }` case) | 30–70 | FR-AUTH-13, FR-AUTH-40, FR-AUTH-43 |
| 6 | SRV-CONFIG; deploy/reader.example.yaml | `sharing` is documented as the sign-up section (SRV-AUTH owns `signup`); `sectors` cites ADR-0015 and ADR-0017 rather than "ADR-0016/0017". The example drops `invitations: false` and keeps `signup: "open"` under `sharing:` (a bare `sharing:` is null and fails VEC-DEPLOY-1) | 5–15 | none: text only, unless the example's expected-load fixture lists the key |
| 7 | SRV-SEARCH | FR-SEARCH-22's caller reads (user id, account role, provider presence); FR-SEARCH-30 and INV-SEARCH-12 drop "until SRV-SHARE"; the `adr:` list loses ADR-0016. No code change: `Caller.roles` and the request hash stay | 5–15 | FR-SEARCH-22, FR-SEARCH-30, INV-SEARCH-12 change wording only; their tests are unchanged |
| 8 | Text-only spec edits | SRV-INGEST (FR-INGEST-15's reason "sharing is deferred" becomes "only the owner creates courses in v1 (ADR-0045 Decision 3)"; the import-key note says "a second importing owner"); SRV-LESSON (header, FR-LESSON-11, FR-LESSON-20 "equal until SRV-SHARE" becomes "always equal", out of scope); WEB-MANAGE (header lines on "every learner once SRV-SHARE lands", `adr:`, out of scope, FR-MANAGE-4 "owner-only until SRV-SHARE" becomes "owner-only"); WEB-UI (out of scope); SRV-AGENT (the SRV-SHARE open question dropped); SRV-LEARNER (draft; header); the `reader.ingest.routes` docstring; the e2e/live/stage-1.sh comment | 20–40 | FR-INGEST-15, FR-LESSON-11, FR-LESSON-20 and FR-MANAGE-4 change wording only; their tests are unchanged |
| 9 | Pointer lines and records (this change) | One pointer line in each of the 19 amended ADRs and in ADR-0016 (A3); docs/roadmap.md: stage 8 marked removed, totals, the handoff table, and `ADR-0045, once accepted:` sentences in the OPS-CLI, OPS-DEPLOY, SRV-AUTH, SRV-SEARCH, OPS-SANDBOX, SRV-KERNEL and SRV-MCP rows; docs/architecture.md section 4 and its context diagram; README.md; docs/progress.yaml | done here | none |

## Open questions

1. Accept this ADR, and set ADR-0016 to `rejected` (H3)? `rejected`, not `superseded`: ADR-0016 was never accepted, and nothing replaces it.
2. With stage 8 gone, a non-owner account (sign-up or configured learner) can never hold a course in v1 (Decision 3). Which do you want?
   - (a) Keep open sign-up as it is: accounts can be created and approved, and sign in to an empty app.
   - (b1) Set `sharing.signup: "off"` in your reader.yaml or in the settings screen: a config change under ADR-0031 and ADR-0036, no ADR.
   - (b2) Change the default when the key is absent to `"off"`: this needs your amendment note on ADR-0031 (Decision 1, "Switch") and an SRV-AUTH FR-AUTH-23 change with its tests.
   - (c) A follow-up ADR: either remove sign-up and learner accounts (option C), or let a non-owner account create its own courses on its own provider.

## Sources

- Owner, 2026-12-04, in the session (quoted in Context).
- docs/roadmap.md stage 8; docs/progress.yaml tasks S8.SRV-SHARE, S8.WEB-COHORT, S8.live.
- `git grep` over `main` at 04f0a1d7 for `sharing`, `kernel-pair`, `sb-pair`, `fwd-pair`, `cohort`, `invitation`, `viewer`, `mentor`, `partner`, `pair session`, `course roles`, `SRV-SHARE`, `WEB-COHORT`, `ADR-0016`, `stage 8`. Hits where "pair" or "shared" has another meaning (pack link runs, `principle_pair`, paired tests, shared helpers, networks shared by services) are excluded.
- ADR-0031 Decision 5 and 7; SRV-INGEST FR-INGEST-15; ADR-0039 B8; SRV-OBS FR-OBS-41; SRV-SEARCH FR-SEARCH-8, FR-SEARCH-22, INV-SEARCH-4 (the account role in the request hash).

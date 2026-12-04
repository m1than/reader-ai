---
id: ADR-0045
title: Sharing, roles for other people, paired study and teaching programs leave the product (stage 8 removed; ADR-0016 to be rejected)
status: proposed            # proposed -> accepted | rejected; accepted -> superseded. Only the owner raises status (hook H3)
date: 2026-12-04
verified_by: "proposed: trace-check green with no task, spec `paths` or roadmap stage naming SRV-SHARE or WEB-COHORT as work to do; after V.drop-sharing-cleanup, `git grep -nE 'kernel-pair|sb-pair|fwd-pair'` over deploy/, server/, spec/, sandbox/ and e2e/ finds nothing, OPS-DEPLOY's reachability fixture (VEC-DEPLOY-2) and the OPS-CLI kernel plans (VEC-CLI-3) list no pair kernel, and the SRV-AUTH data model has no `invitations` table"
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
  - the static Compose service `kernel-pair-1` on its own network `sb-pair-1`, the bounded pair pool of ADR-0022. It is in deploy/compose.yaml, in OPS-DEPLOY, OPS-CLI, OPS-SANDBOX and SRV-KERNEL, in their fixtures and tests, in `reader.cli.kernelvm.POOL` and in the kernel-token name pattern of `reader.cli.stack`. Under ADR-0042's runtime B it also gets a VM, a forwarder `fwd-pair-1` and a token;
  - the stub table `invitations` (SRV-AUTH, migration `0001_auth`). No route uses it; the account delete path removes its rows;
  - `sharing.invitations: false` in deploy/reader.example.yaml, a key nothing reads;
  - an empty `roles` field on the `find` caller (`reader.search.find`, SRV-SEARCH FR-SEARCH-22), recorded on its trace.
- **Text that defers to stage 8**: spec comments ("until SRV-SHARE"), out-of-scope lists, `adr:` lists that name ADR-0016, and sentences in 19 other ADRs, listed in Amends.

## Options

| Option | Gives | Costs (numbers) |
| --- | --- | --- |
| **A. Remove the capability; amend by delta; clean up once accepted** | The scope matches the owner's decision; one service, one network and one table fewer to run, test and reason about | This ADR, one pointer line in each of 19 ADRs, and a cleanup of about 40 files (Rework) after acceptance |
| B. Keep ADR-0016 and stage 8, postponed to v2 | No edits now | The pair kernel and its network stay in every Compose render, reachability fixture and runtime-B plan; specs keep deferring to a stage the owner called superfluous |
| C. Remove the whole multi-user surface (sign-up and approval too) | One account, no auth surface beyond the owner | Reverses ADR-0031, an accepted owner decision of 2026-11-23 the owner did not revisit; deletes built and tested code (SRV-AUTH FR-AUTH-23..32, WEB-ACCOUNTS) |

## Decision

**1. Out of scope:**
- sharing a course, lesson, finding, lab or page with another person, by invitation or by link;
- roles on another person's course (viewer, learner, mentor, editor) and invitation links;
- paired study and teaching programs: cohorts, progress boards, pair sessions on one kernel and one chat, partner check-ins, mentor views and assignments.

Roadmap stage 8 is removed, and with it the specs SRV-SHARE and WEB-COHORT and the live check `e2e/live/stage-8.sh`.

**2. ADR-0016 is to be rejected.** The owner sets its status to `rejected` (H3) when he accepts this ADR. ADR-0016's Context gets a pointer line now. Its sentences that later ADRs relied on are amended below; nothing in ADR-0016 survives in another form.

**3. What stays:**
- **Accounts other than the owner's.** ADR-0031 (open sign-up with owner approval) was its own owner decision of 2026-11-23; it rejected ADR-0016's invitation model (its option B). It does not exist only for sharing, so it stays. Its consequence becomes permanent: an approved account reads only its own courses, and with no provider and no kernel granted, it has none (Amends row ADR-0031).
- **The `sharing` section of reader.yaml keeps its name**, holding only `signup`. Renaming it to, say, `auth.signup` would touch accepted ADR-0031 and ADR-0036, SRV-AUTH, SRV-CONFIG, WEB-MANAGE, the audit allow-list and the example config, for no behaviour change.
- **Owner isolation** (INV-SEARCH-1, every `owner_id`) and ADR-0005's credential invariant (a request runs only on the credentials of the user it is attributed to) stay. With sign-up accounts, MCP clients and judges they still have work to do.
- **The `personal-use` licence and ADR-0039 B8's per-channel table** stay. MCP is now the only path by which source text leaves its owner, and the restricted MCP row governs it.
- **Per-user kernels** (`kernel-user-<handle>`), `kernel-verify` and `kernel-agent` stay as ADR-0022 and ADR-0042 fix them. ADR-0022's one-principal-per-container rule and the reset between principals are unchanged; they apply to `kernel-verify` and `kernel-agent`.
- **Research notes and plans** (docs/research/*, docs/plans/*) are dated records and are not edited.

**4. In force once accepted.** Until the owner accepts this ADR, nothing in the code, the config or an approved spec changes. Only the roadmap, docs/architecture.md, README.md and docs/progress.yaml record the owner's decision now (A4).

## Rejected options — why (numbers)

- **B. Postpone.** It contradicts the owner's words ("лишнее точно", "definitely superfluous"). It keeps 1 Compose service, 1 network and 1 table, which appear in at least 13 approved spec items (Rework row 1–4), for a capability with 0 lines built.
- **C. Remove sign-up too.** The owner named joint study, not accounts. ADR-0031 is accepted, and SRV-AUTH FR-AUTH-23..32 and WEB-ACCOUNTS FR-ACCOUNTS-1..5 are built. Removing them needs its own owner decision; Open question 1 asks for it.

## Consequences

- **Easier:** one kernel service fewer in every mode. With one configured user, runtime B (ADR-0042) plans 4 VMs, 4 forwarders and 4 tokens (`kernel-verify`, `kernel-agent`, `kernel-pair-1`, one `kernel-user-<handle>`; OPS-CLI `kernel-plan-b.yaml`); without the pair kernel it plans 3 of each. The api's only kernel route is to user kernels. The reachability matrix of VEC-DEPLOY-2 loses one service and all its pairs.
- **Simpler specs:** no "until SRV-SHARE" scopes. Owner isolation is the permanent scope of search, lessons, tutor and the knowledge base, not an interim one.
- **Forbidden:** serving one user's course, lesson, finding, pack or source text to another user through any route except the owner's own MCP clients. A request for this is a new ADR (`revisit_when`).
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
| ADR-0005 (proposed) | Context, the sharing constraint; Decision, the invariant; Resolved question 2 | Sharing and paired programs must never route another person's requests through the owner's subscription; "a shared course, a pair session or an MCP call never borrows another user's credentials"; an invited person without a provider is read-only (ADR-0016) | The invariant stays, stated over what remains: "a sign-up account's request or an MCP call never borrows another user's credentials". The sharing constraint lapses. Resolved question 2 keeps "every agent action runs on the credentials of the person it acts for"; its invited person and read-only access lapse | The invariant still binds sign-up accounts (ADR-0031) and MCP |
| ADR-0006 (proposed) | Context, load profile | "single owner plus a few partners" | "single owner plus approved sign-up accounts (ADR-0031)"; the rate estimate (below 1 job/s) is unchanged | No study partners |
| ADR-0008 (proposed) | Decision 4 | "`personal-use` material is never exposed through sharing or MCP (ADR-0015, ADR-0016)" | "… never exposed through MCP (ADR-0015) beyond ADR-0039 B8's MCP row" | MCP is the only remaining path |
| ADR-0008 | Rejected, PyMuPDF4LLM / Marker | "reader-ai is served over a network to study partners (ADR-0016)" | "… to other accounts (ADR-0031) and, in v2, to paying users (ADR-0017)"; the copyleft argument and the decision are unchanged | The network-use clause still applies |
| ADR-0010 (proposed) | The four laws, Attractive; Notifications | "paired programs as 'a culture where the behavior is normal' (ADR-0016)"; notifier event `partner_checkin` ("a partner's check-in") | Both dropped. The engaging first artefact and the identity line stay; the event list is `daily_cue, missed_day, gate_waiting, budget_warning` | No cohorts or partners |
| ADR-0011 (proposed) | Decision, `reader.yaml` contents | "… sectors, and sharing defaults" | "… sectors, and the sign-up mode (`sharing.signup`, ADR-0031)"; the section keeps its name (Decision 3) | Only `signup` remains in `sharing` |
| ADR-0012 (proposed) | Authentication; the pointer note on declared kernel services | "Others join by invitation link (ADR-0016)"; `kernel-pair-1..N` among the generated kernel services | Accounts come from `users[]` or from sign-up with owner approval (ADR-0031); there are no invitation links. The declared set has no pair pool | Decision 1 |
| ADR-0013 (proposed) | Context; components | "shared views" among what must render; `CohortBoard` among the product components | Both dropped | No cohorts, nothing shared |
| ADR-0015 (proposed) | Access | "Every result is filtered by the caller's course roles (ADR-0016)" | "Every result is scoped to the caller's own data (owner isolation, INV-SEARCH-1)" | No course roles |
| ADR-0017 (proposed) | Plans table, row "Pages shared with people outside the platform"; export, `materials/` row | Read-only for the recipient on every plan; "Material shared with them under `personal-use` is listed by title and sha256" | The plans row is removed; the `materials/` row holds only files this user uploaded | Nothing is shared with a user |
| ADR-0022 (accepted) | Decision, declared kernel services; shared services; isolation invariant | `kernel-pair-1..N`: a bounded pair pool (ADR-0016), N from config, default 1; "each `kernel-pair-*` serve exactly one … session"; "a session waits when the pool is exhausted" | No pair pool. The declared set is `kernel-<user>`, `kernel-verify`, `kernel-agent`; the shared-services rule names `kernel-verify` and `kernel-agent`; "the pool" means those two | Decision 1 |
| ADR-0025 (accepted) | Decision rule 5, routes | "the api relay reaches `kernel-<user>` and `kernel-pair-*` (ADR-0022)" | "the api relay reaches `kernel-<user>`" | No pair kernel |
| ADR-0031 (accepted) | `revisit_when`; Decision 7 (Cost); Resolved question 5 | Clause "SRV-SHARE (stage 8) gives approved learners access to shared courses"; "Until SRV-SHARE (stage 8) shares courses, an approved learner signs in to an empty lesson list"; "An approved learner before stage 8 signs in to an empty lesson list: acceptable" | The `revisit_when` clause is dropped, since it can no longer fire. An approved account reads only its own courses; with no provider and no kernel granted it has none, permanently, not until stage 8. The rest of ADR-0031 is unchanged, including option B, kept for the record | Decision 3 |
| ADR-0032 (accepted) | `revisit_when` | "a second user needs the dashboard (ADR-0016/0017)" | "… (ADR-0017)" | ADR-0016 leaves |
| ADR-0039 (accepted) | P10 | "A shared course gives its members role-filtered read access to the course owner's packs (ADR-0016) … until SRV-SHARE specifies course reads" | "Scope: one manifest per user; owner isolation (INV-SEARCH-1) is permanent; no read spans two users' manifests" | No course reads |
| ADR-0039 | B8, invariants 1 and 2; "Entitled caller"; the cross-user test | Results filtered by course roles (ADR-0015, ADR-0016); text leaves its owner through MCP and sharing; an entitled caller is the owner or a user with their own copy (ADR-0016); the cross-user test "becomes meaningful with course reads and is listed as a required test of the SRV-SHARE spec" | Results are scoped to the caller's own manifest. Text leaves its owner only through MCP, under the MCP row. The entitled caller is the pack's owner; the own-copy rule stays in code and is reachable only within one user's own materials. The cross-user test stays in SRV-SEARCH as an owner-isolation regression test (INV-SEARCH-12) | Decision 1 |
| ADR-0042 (accepted) | Context, "Today"; Decision, Reach | `kernel-pair-1` among the kernel services; forwarders on `sb-pair-1`; "api to user and pair kernels" | No pair kernel, no `sb-pair-1`; "api to user kernels". Under runtime B a one-user plan has 3 kernel VMs, forwarders and tokens, not 4 | No pair kernel |

ADR-0016 is not amended: Decision 2 proposes it for rejection, and its pointer line says so. Whatever the table does not name stays in force (A2). Mentions of ADR-0016 in other parts of these ADRs that decide nothing, such as their option tables kept for the record, are read through this table.

## Rework (A8)

Done by the task `V.drop-sharing-cleanup`, only after the owner accepts this ADR. Approved specs change together with their tests (H2).

| Order | Artifact | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | OPS-DEPLOY; deploy/compose.yaml | Drop the `kernel-pair-1` service, the `sb-pair-1` network and the api's membership in it; fixtures `reachability.yaml` and `cli-override-b.example.yaml` lose every pair-kernel and `fwd-pair-1` row; tests `test_compose_kernels.py`, `test_compose_networks.py`, `test_compose_render.py`, `test_kernel_fwd.py` | 60–120 | FR-DEPLOY-1, FR-DEPLOY-3, FR-DEPLOY-18, INV-DEPLOY-4, VEC-DEPLOY-2 |
| 2 | OPS-CLI; `reader.cli.kernelvm`, `reader.cli.stack` | `POOL` loses `kernel-pair-1`; the kernel-token name pattern has three forms (`kernel-pair-2` is already refused); fixtures `delivery-plan.yaml`, `kernel-plan-b.yaml` (port pairs renumbered or the pair's left unused, decided in the spec); tests `test_kernelvm.py`, `test_runtime_b.py`, `test_watcher.py`. Coordinates with `V.kernel-runtime-b` (blocked), which builds on these plans | 60–120 | FR-CLI-5, FR-CLI-6, FR-CLI-26, VEC-CLI-3 |
| 3 | OPS-SANDBOX | Scope note, INV-SANDBOX-7 and VEC-SANDBOX-2 without the pair kernel; probe `dns-other-kernel` without it; `test_invariants.py`, `test_vm_token.py`, `test_worker_lanes_live.py`; `test_vm_bench.py` benches a kernel that remains (a user kernel) instead of `kernel-pair-1` | 30–60 | INV-SANDBOX-7, VEC-SANDBOX-2 |
| 4 | SRV-KERNEL | Drop the stage-8 out-of-scope item; FR-KERNEL-1 and VEC-KERNEL-3 name the pool as `kernel-verify`, `kernel-agent`; `naming.yaml`'s `pair-1` handle row keeps its point (a handle never reaches a pool service) against `kernel-verify` | 10–30 | FR-KERNEL-1, VEC-KERNEL-3 |
| 5 | SRV-AUTH | A migration drops `invitations`; the data model, the out-of-scope comments and the `adr:` list lose it and ADR-0016; `reader.auth.manage.OWN_TABLES` and the account delete lose the table | 30–60 | FR-AUTH-13, FR-AUTH-40, FR-AUTH-43 |
| 6 | SRV-CONFIG; deploy/reader.example.yaml | `sharing` is documented as the sign-up section (SRV-AUTH owns `signup`), and `sectors` cites ADR-0015 rather than ADR-0016; the example drops `invitations: false` | 5–15 | none: text only, unless the example's expected-load fixture lists the key |
| 7 | SRV-SEARCH; `reader.search.find` | FR-SEARCH-22's caller is (user id, provider presence): the empty `roles` field and its trace attribute go; FR-SEARCH-30 and INV-SEARCH-12 drop "until SRV-SHARE"; the `adr:` list loses ADR-0016 | 10–30 | FR-SEARCH-22, FR-SEARCH-30, INV-SEARCH-12 |
| 8 | Text-only spec edits | SRV-LESSON (header, FR-LESSON-11, FR-LESSON-20 "equal until SRV-SHARE" becomes "always equal", out of scope); WEB-MANAGE (header, `adr:`, out of scope, FR-MANAGE-4 "owner-only until SRV-SHARE" becomes "owner-only"); WEB-UI (out of scope); SRV-AGENT (the SRV-SHARE open question dropped); SRV-INGEST (the import-key note says "a second importing owner"); SRV-LEARNER (draft; header); `reader.ingest.routes` docstring; the e2e/live/stage-1.sh comment | 20–40 | FR-LESSON-11, FR-LESSON-20 and FR-MANAGE-4 change wording only; their tests are unchanged |
| 9 | Pointer lines and records (this change) | One pointer line in each of the 19 amended ADRs and in ADR-0016 (A3); docs/roadmap.md stage 8 marked removed; docs/architecture.md section 4 and its context diagram; README.md; docs/progress.yaml | done here | none |

## Open questions

1. Accept this ADR, and reject ADR-0016 (H3)?
2. Sign-up stays (Decision 3). Without sharing, an approved sign-up account has no lessons, no provider and no kernel, so it can sign in and do nothing else until you grant it a provider in `users[]`. Keep open sign-up as it is, or set `sharing.signup: "off"` as the default? The second is a config change under ADR-0031 and ADR-0036, not a new ADR.

## Sources

- Owner, 2026-12-04, in the session (quoted in Context).
- docs/roadmap.md stage 8; docs/progress.yaml tasks S8.SRV-SHARE, S8.WEB-COHORT, S8.live.
- `git grep` over `main` at 04f0a1d7 for `sharing`, `kernel-pair`, `sb-pair`, `fwd-pair`, `cohort`, `invitation`, `viewer`, `mentor`, `partner`, `pair session`, `SRV-SHARE`, `WEB-COHORT`, `ADR-0016`, `stage 8`. Hits where "pair" or "shared" has another meaning (pack link runs, `principle_pair`, paired tests, shared helpers, networks shared by services) are excluded.

---
id: ADR-0048
title: Notifications run in their own service — `worker-notify` serves only the `notify` lane, holds the bot token and the database password, reaches Postgres on its own network and api.telegram.org only through an allowlisting egress proxy (amends ADR-0025, ADR-0012)
status: proposed
date: 2026-12-07
verified_by: "proposed: SRV-EVENTS lane tests (the `notify` lane serves exactly the `notify` queue at concurrency 1 with no start sweep; the main lane does not fetch `notify` jobs; `notify` is reserved to `notify.deliver` and `notify.pump`; `notify.pump.tick` sits on `notify`); SRV-NOTIFY's canary (INV-NOTIFY-2) and its client test (base URL fixed, `follow_redirects=False`, the proxy URL explicit); OPS-DEPLOY isolation tests extended to `worker-notify` (networks exactly `notify-db`, `otel`, `notify-proxy`; no route to agent-proxy, mcp, sandboxes, kernels or embed; a direct TCP connect from `worker-notify` to an internet address fails; through the proxy a CONNECT to any host or port other than `api.telegram.org:443` is refused; `notify-egress` has exactly one member, the proxy; non-root, read-only root, cap-drop ALL, no-new-privileges for both services); the stage-2 live check's Telegram step"
revisit_when: "A second outbound notification channel (email, a webhook to a user's host) is enabled, or notification volume exceeds 1 message per second sustained (an initial policy value, not measured: v1 expects a few messages a day per user), or the instance moves to a VPS with a public URL (Telegram webhooks, ADR-0012)"
supersedes: []
amends: [ADR-0025, ADR-0012]
---

## Context

ADR-0010 puts notifications behind a `Notifier` port, Telegram first, pulled with getUpdates while v1 has no public
URL (ADR-0012), and delivered through the job queue (ADR-0006). SRV-NOTIFY specifies the port, the Telegram adapter,
linking and delivery (docs/roadmap.md stage 2; plan finish-v1-2026-12 track A1).

What accepted decisions already settle, so the code does not wait for this ADR:

- **The main worker cannot send.** ADR-0025 (accepted) rule 4: "`worker`: runs agent stages; holds the DB DSN;
  tools by allow-list"; rule 5 lists its routes (agent-proxy, Postgres, Rotel, mcp, the kernels) and forbids non-provider
  traffic through agent-proxy. A bot token beside agent code with a route out is the topology ADR-0025's finding 1
  removed. So `notify` jobs may not run on the main lane, whatever is decided here.
- **Hence a lane.** Under ADR-0039 B7b's lanes (SRV-EVENTS FR-EVENTS-9) SRV-EVENTS declares a `notify` lane (queue
  `notify` only, concurrency 1, the queue reserved to `notify.deliver` and `notify.pump`, the pump's tick on that
  queue; FR-EVENTS-49), and SRV-NOTIFY is written for "the process that serves `notify`". With no service running
  that lane, `notify` jobs stay queued: nothing is sent and nothing is exposed.

What this ADR decides is the service that runs the lane: its secrets, networks and egress. `worker-judge` is the
precedent: the worker image serving one lane, on its own database network `judge-db` because `core` also holds `mcp`.

## Options

| Option | Gives | Costs (numbers) |
| --- | --- | --- |
| **E. `worker-notify` plus an allowlisting forward proxy** (`notify-proxy` internal network between them; the proxy alone on `notify-egress`; HTTPS CONNECT to `api.telegram.org:443` only) | No agent code where the token is; a compromised `worker-notify` reaches only Telegram's API (still enough to send data to a bot an attacker owns, through the Bot API) | Two new services (the proxy: a small CONNECT proxy such as tinyproxy or Caddy's forward proxy, an image to pin and harden; memory of both not measured: a hypothesis, OPS-DEPLOY measures them as for worker-judge); three networks; the adapter speaks through an explicit proxy URL |
| A. `worker-notify` alone on a bridge with a route out | One service less than E | **The first container holding the database password (every user's data) and an unfiltered route out**: to any internet host and to the Mac host and its LAN (a non-internal bridge routes there). Today the worker has the DSN and no egress, agent-proxy has egress and no DSN |
| R. (with A or E) a Postgres role for `worker-notify` limited to the tables its kinds touch | Bounds what a compromise can read | The lane also writes `job_keys`, `procrastinate_*` and `events`, shared by every module (job args of every user); roles are not modelled anywhere yet (SRV-AUTH migrates as one superuser). Worth its own decision when a second non-agent egress service appears (open question 3) |
| B. The main worker gets the token and an egress route | No new service | Contradicts ADR-0025 rules 4 and 5 |
| C. Send through agent-proxy | No new route | Contradicts ADR-0025 rule 5 (credential injection and routes for provider hosts only) |
| D. The api process sends | The api already faces the user | The api has no route out (ADR-0012); inline sends lose the queue's retries and idempotency (ADR-0010) |

## Decision

Option E. OPS-DEPLOY adds two static services:

- `worker-notify`: `reader-server --role worker --lane notify`, the worker's hardening (non-root, read-only root,
  tmpfs home, cap-drop ALL, no-new-privileges), networks `notify-db` (internal: Postgres and `worker-notify` only, as
  `judge-db`), `otel` and `notify-proxy` (internal: `worker-notify` and the proxy only). It joins no other network
  and never starts the agent CLI. The Telegram adapter uses the proxy by an explicit proxy URL (not the environment),
  with its base URL fixed to `https://api.telegram.org` and redirects off.
- `notify-egress-proxy`: a pinned CONNECT proxy that allows `api.telegram.org:443` only, on `notify-proxy` and
  `notify-egress` (a bridge with a route out, whose only member it is), with the same hardening and no secret.

OPS-CLI's delivery plan gives the declared notification secrets (SRV-NOTIFY `secret_refs`) to `worker-notify` only.
That process resolves them at start (a missing one fails the start; Compose restarts it until `reader up` has
delivered the files) and passes them to `worker.run(secret_values=…)`, so SRV-EVENTS' payload checks (FR-EVENTS-10)
and its canaries cover the token.

If the owner chooses A instead (open question 1), the text in force is this Decision with the proxy removed:
`worker-notify` joins `notify-egress` directly instead of `notify-proxy`, the adapter uses no proxy, and the
`verified_by` items about the proxy are dropped.

## Rejected options — why (numbers)

- **A** (unless chosen): one container with the whole database and an open route to the internet and the host's LAN.
- **B.** The code-executing agent and a bearer credential with a route out in one container: ADR-0025's finding 1.
- **C.** The proxy would hold two credentials of different trust and route a non-provider host; rule 5 forbids it.
- **D.** No retry (ADR-0010: "delivery goes through the job queue") and no egress in the api.
- **R** is deferred, not rejected (open question 3).

## Consequences

- Residual risk under E: `worker-notify` holds the database password and can reach Telegram's Bot API, so a
  compromise could still exfiltrate through a bot the attacker controls. Its code surface is small: two job kinds,
  the Bot API client, no agent, no user code, no kernel.
- Until OPS-DEPLOY and OPS-CLI implement it (task S2.notify-deploy), `notify` jobs stay queued; the stage-2 Telegram
  step cannot pass. SRV-NOTIFY's code and tests do not depend on this ADR.
- Linking latency is bounded by the `notify` lane's own work (one pump a minute at a priority above deliveries), not
  by a compile stage. A `notify.deliver` left `doing` by a killed lane keeps its key's lock until the main lane's
  sweep finishes it (the recovery bound plus the main lane's current job, up to about an hour behind `search.embed`).
- The agent's own Telegram channel (tools/agent/notify.mjs, ADR-0019) uses the same bot today. Two getUpdates
  consumers of one bot conflict (Bot API 409), and `notify.mjs link` takes the last chat that wrote to the bot
  (open question 2).

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0025 | Rule 4, Compose services | `agent-proxy`, `worker`, the kernel services | Plus `worker-notify` (holds the DB DSN and the notification secrets, runs no agent) and `notify-egress-proxy` (no secret) | Decision |
| ADR-0025 | Rule 5, routes and egress | The worker's routes; provider hosts only through agent-proxy | Plus: `worker-notify` reaches Postgres on `notify-db`, Rotel, and `api.telegram.org:443` only through `notify-egress-proxy`; the proxy alone is on `notify-egress` | Decision |
| ADR-0012 | Compose layout | The services and networks as ADR-0025, -0039 and -0042 left them | Plus `worker-notify`, `notify-egress-proxy` and the networks `notify-db`, `notify-proxy`, `notify-egress` | Decision |

Whatever the table does not name stays in force (A2). This ADR adds one pointer line each to ADR-0025 and ADR-0012.

## Rework (A8)

Rows 1–3 rest on ADR-0025 (accepted) and are not gated by this ADR: they put `notify` work in its own lane, which
runs nowhere until a service exists. Rows 4–6 start only after acceptance. On rejection, rows 4–6 are not done, and
the `notify` lane stays unserved until another decision names its service; rows 1–3 stay.

| Order | Artifact | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | SRV-EVENTS (V/events-notify) | `LANES` gains `notify`; `RESERVED_QUEUES`; a claimed queue's ticks on that queue | 40–80 | FR-EVENTS-9, INV-EVENTS-9 (amended by FR-EVENTS-49) |
| 2 | SRV-AUTH (V/events-notify, paired lines) | `--lane` choices from `LANES`; `_run_worker` resolves the notify lane's secrets at start | 10–20 | FR-AUTH-2 (the worker role's lane) |
| 3 | SRV-NOTIFY (new, V/events-notify) | Process-agnostic: "the process that serves `notify`"; the adapter's proxy URL setting (None until row 4) | 5–10 | none |
| 4 | OPS-DEPLOY (after acceptance; task S2.notify-deploy) | `worker-notify` (with `READER_CONFIG` and the reader.yaml bind, on `otel`, listening on no port), `notify-egress-proxy` (pinned image), `notify-db`, `notify-proxy`, `notify-egress`; the `/run/secrets` tmpfs with a wait wrapper that waits for every file planned for the service, not only `db-password`; isolation tests (also: `notify-egress-proxy` unreachable from `otel` members); memory measured; if Caddy is the proxy, a custom build with the forward-proxy plugin | 80–150 | FR-DEPLOY-1, FR-DEPLOY-5, FR-DEPLOY-10, FR-DEPLOY-13, FR-DEPLOY-16, INV-DEPLOY-2, INV-DEPLOY-5, VEC-DEPLOY-2, VEC-DEPLOY-3 |
| 5 | OPS-CLI (after acceptance; task S2.notify-deploy) | `make_plan` delivers `secret_refs(config)` to `worker-notify` only; the reader.yaml bind adds `worker-notify` (FR-CLI-4's exact list); backup and restore stop and start `worker-notify` with the other database writers (FR-CLI-17, -18); `reader doctor`'s hostfile check covers the references | 40–80 | FR-CLI-4, FR-CLI-5, FR-CLI-17, FR-CLI-18, VEC-CLI-2, VEC-CLI-3 |
| 6 | docs/roadmap.md, docs/progress.yaml (this change) | A sentence in the SRV-NOTIFY, SRV-EVENTS, OPS-DEPLOY and OPS-CLI rows; tasks S2.owner.adr-0048 and S2.notify-deploy, needed by S2.live | 10 | none |

## Open questions

1. Accept E (recommended: `worker-notify` behind an allowlisting proxy), or A (one service less, an open route out)?
2. One bot for both the agent channel and the product, or a new bot for the product (a second token file)?
   Recommended: a new bot.
3. A restricted Postgres role for `worker-notify` (option R): now, or when a second non-agent egress service appears?
   Recommended: later.

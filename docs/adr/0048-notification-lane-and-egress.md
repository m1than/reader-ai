---
id: ADR-0048
title: Notifications run in their own worker lane — a `worker-notify` service that serves only the `notify` queue, holds the bot token and the database password, reaches Postgres on its own network and the internet only through a new `notify-egress` network (amends ADR-0025, ADR-0012)
status: proposed
date: 2026-12-07
verified_by: "proposed: SRV-EVENTS lane tests (the `notify` lane serves exactly the `notify` queue at concurrency 1 with no start sweep; the main lane does not fetch `notify` jobs; `notify` is reserved to `notify.deliver` and `notify.pump` (`queue_reserved`); `notify.pump.tick` sits on `notify`); SRV-NOTIFY's canary (INV-NOTIFY-2: the bot token in no log record, table, job argument or response) and its client test (base URL fixed, `follow_redirects=False`, `trust_env=False`); OPS-DEPLOY isolation tests extended to `worker-notify` (networks exactly `notify-db`, `otel`, `notify-egress`; no route to agent-proxy, mcp, sandboxes, kernels or embed; non-root, read-only root, cap-drop ALL, no-new-privileges); the stage-2 live check's Telegram step"
revisit_when: "A second outbound notification channel (email, a webhook to a user's host) is enabled, or notification volume exceeds 1 message per second sustained, or the instance moves to a VPS with a public URL (Telegram webhooks, ADR-0012)"
supersedes: []
amends: [ADR-0025, ADR-0012]
---

## Context

ADR-0010 puts notifications behind a `Notifier` port, Telegram first, pulled with getUpdates while v1 has no public
URL (ADR-0012), and delivered through the job queue (ADR-0006). SRV-NOTIFY specifies the port, the Telegram adapter,
linking and delivery (docs/roadmap.md stage 2; plan finish-v1-2026-12 track A1).

Two facts make the adapter's process a decision of its own:

- **No route out.** ADR-0025 (accepted) rule 5 lists the worker's routes: agent-proxy, Postgres, Rotel, mcp and the
  kernels; provider hosts only through agent-proxy. deploy/compose.yaml puts the worker on internal networks only, and
  OPS-DEPLOY INV-DEPLOY-5 says the `egress` network has exactly one member, agent-proxy. The worker cannot reach
  `api.telegram.org`.
- **The token beside agent code.** The worker runs agent stages (ADR-0025 rule 4: it holds the database DSN only). A
  bot token in its `/run/secrets`, with a route out, is the token-next-to-code-execution topology ADR-0025 removed
  for the provider token (its finding 1). Rule 5 also forbids sending non-provider traffic through agent-proxy.

The job queue already has lanes (ADR-0039 B7b, SRV-EVENTS FR-EVENTS-9): `worker-judge` is the worker image serving
only the `judge` queue, on its own database network `judge-db` because `core` also holds `mcp`.

## Options

| Option | Gives | Costs (numbers) |
| --- | --- | --- |
| **A. A `notify` lane in its own service `worker-notify` with a direct route out** | No agent code runs where the bot token is; deliveries and the getUpdates pump never wait behind a compile stage on the main lane's single slot | One more static service (memory not measured: a hypothesis, the worker image's Python process without an agent CLI; OPS-DEPLOY measures it as for worker-judge). **The first container that holds both the database password (every user's data) and an unfiltered route to the internet**: today the worker has the DSN and no egress, agent-proxy has egress and no DSN. A compromise of `worker-notify` (a dependency, a parser bug in the Bot API answer path) could send the database out |
| E. Option A, plus an allowlisting forward proxy as the only member of `notify-egress` (HTTPS CONNECT to `api.telegram.org:443` only) | Host filtering at the network: a compromised `worker-notify` reaches only Telegram's API (still enough to send data to a bot the attacker owns, through the Bot API) | A second new service (a small CONNECT proxy, e.g. Caddy's forward proxy or tinyproxy: an image to pin and harden), its config and tests; the adapter speaks through a proxy |
| B. The main worker gets the token and an egress route | No new service | Contradicts ADR-0025 rules 4 and 5; a prompt-injected agent tool path sits next to the bot token with a route out |
| C. Send through agent-proxy | No new route | Contradicts ADR-0025 rule 5 (credential injection and routes for provider hosts only); mixes a second credential into the proxy |
| D. The api process sends | The api already faces the user | The api has no route out either (ADR-0012); sends would run in requests, not jobs, losing retries and idempotency (ADR-0010) |

## Decision

Option A, with E as the owner's choice in open question 1. SRV-EVENTS' `LANES` gains `notify`: queues exactly
`notify`, concurrency 1, no start sweep and no sweep queue (the main lane's sweep still covers stalled `notify` jobs),
no start hooks; the `notify` queue is reserved to `notify.deliver` and `notify.pump` (`queue_reserved`), so no other
code runs there; the pump's periodic tick sits on the `notify` queue. OPS-DEPLOY adds `worker-notify`:
`reader-server --role worker --lane notify`, the worker's hardening (non-root, read-only root, tmpfs home, cap-drop
ALL, no-new-privileges), networks `notify-db` (internal: Postgres and `worker-notify` only, as `judge-db`), `otel`,
and `notify-egress` (a bridge with a route out; Docker networks do not filter by host, so under A the host limit is
the adapter's fixed base URL `https://api.telegram.org` with redirects and environment proxies off). It does not join
`core`, `agentnet`, `sb-*`, `embed` or `obs`, and never starts the agent CLI. OPS-CLI's delivery plan gives the
declared notification secrets (SRV-NOTIFY `secret_refs`) to `worker-notify` only. That process resolves them at start
(a missing one fails the start; Compose restarts it until `reader up` has delivered the files) and passes them to
`worker.run(secret_values=…)`, so SRV-EVENTS' payload checks (FR-EVENTS-10) and its canaries cover the token.

## Rejected options — why (numbers)

- **B.** One container would hold both the code-executing agent and a bearer credential with a route to an
  internet host; ADR-0025's finding 1 is exactly that, rated as the reason for the proxy.
- **C.** The proxy would hold two credentials of different trust and route a non-provider host, which rule 5 forbids
  and tests.
- **D.** A request that sends inline has no retry (ADR-0010: "delivery goes through the job queue") and the api has no
  egress.

## Consequences

- Residual risk of A, stated for the owner: `worker-notify` holds the database password and can reach any internet
  host. Its code surface is small (two job kinds, the Bot API client, no agent, no user code, no kernel), but a
  compromise of it is a route for the whole database. E narrows the route to Telegram's API host.
- Until OPS-DEPLOY and OPS-CLI implement it (task S2.notify-deploy), `notify` jobs are queued and not run; the
  stage-2 Telegram step cannot pass. SRV-NOTIFY's code and tests do not depend on this ADR.
- Linking latency is bounded by the `notify` lane's own work (one pump per minute, one delivery's 30 s at most), not by
  a compile stage. A stalled `notify` job waits for the main lane's sweep (recovery bound plus the main lane's current
  job); the pump re-enqueues due rows every minute meanwhile.
- The agent's own Telegram channel (tools/agent/notify.mjs, ADR-0019) uses the same bot today. Two getUpdates
  consumers of one bot conflict (Bot API 409), and `notify.mjs link` takes the last chat that wrote to the bot. A
  separate bot for the product is the clean setup; the owner chooses (open question 2).

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0025 | Rule 4, Compose services | `agent-proxy`, `worker`, the kernel services | Plus `worker-notify`: holds the DB DSN and the notification secrets, runs no agent | Decision |
| ADR-0025 | Rule 5, routes and egress | The worker's routes; provider hosts only through agent-proxy | Plus: `worker-notify` reaches Postgres (on `notify-db`), Rotel, and through `notify-egress` the internet (A) or only `api.telegram.org:443` through the allowlisting proxy (E); its code calls only api.telegram.org | Decision |
| ADR-0012 | Compose layout | The services and networks as ADR-0025, -0039 and -0042 left them | Plus `worker-notify` and the networks `notify-db`, `notify-egress` (and under E the proxy service) | Decision |

Whatever the table does not name stays in force (A2). This ADR adds one pointer line each to ADR-0025 and ADR-0012.

## Rework (A8)

| Order | Artifact | Change | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- |
| 1 | SRV-EVENTS (this change, V/events-notify) | `LANES` gains `notify`; `RESERVED_QUEUES`; a claimed queue's ticks on that queue | FR-EVENTS-9, INV-EVENTS-9 (amended by FR-EVENTS-49) |
| 2 | SRV-AUTH (this change, paired lines) | `--lane` choices from `LANES`; `_run_worker` resolves the notify lane's secrets at start | FR-AUTH-2 (the worker role's lane) |
| 3 | SRV-NOTIFY (new, this change) | Written process-agnostic: "the process that serves `notify`" | none |
| 4 | OPS-DEPLOY (after acceptance; task S2.notify-deploy) | `worker-notify`, `notify-db`, `notify-egress` (and E's proxy); isolation tests; memory measured | FR-DEPLOY-16, INV-DEPLOY-5 |
| 5 | OPS-CLI (after acceptance; task S2.notify-deploy) | `make_plan` delivers `secret_refs(config)` to `worker-notify` only; `reader doctor`'s hostfile check covers them | FR-CLI-5 |
| 6 | docs/roadmap.md, docs/progress.yaml | One sentence in the SRV-NOTIFY row; the task S2.notify-deploy, needed by S2.live | none |

## Open questions

1. Accept option A, or A with E (the allowlisting proxy, one more service)? Recommended: E, because A makes
   `worker-notify` the only container with both the whole database and an open route out.
2. One bot for both the agent channel and the product, or a new bot for the product (a second token file)?
   Recommended: a new bot.

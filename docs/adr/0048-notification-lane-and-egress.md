---
id: ADR-0048
title: Notifications run in their own worker lane — a `worker-notify` service that serves only the `notify` queue, holds the bot token and the database password, and alone joins a new egress network `notify-egress` (amends ADR-0025, ADR-0012)
status: proposed
date: 2026-12-07
verified_by: "proposed: SRV-EVENTS lane tests (the `notify` lane serves exactly the `notify` queue at concurrency 1, no start sweep; the main lane no longer serves `notify`); SRV-NOTIFY's canary (INV-NOTIFY-2: the bot token in no log record, table, job argument or response); OPS-DEPLOY isolation tests extended to `worker-notify` (no route to agent-proxy, sandboxes, kernels, embed or mcp; its only network with a route out is `notify-egress`; the adapter's base URL is fixed to https://api.telegram.org; non-root, read-only root, cap-drop ALL, no-new-privileges); the stage-2 live check's Telegram step"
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
only the `judge` queue. A lane is a queue selection plus a Compose service.

## Options

| Option | Gives | Costs (numbers) |
| --- | --- | --- |
| **A. A `notify` lane in its own service `worker-notify`** | No agent code runs where the bot token is; a route out only where no agent or user code runs; deliveries never wait behind a compile stage on the main lane's single slot | One more static service (its memory not measured yet: hypothesis, the worker image's Python process without an agent CLI; OPS-DEPLOY measures it like worker-judge's); one more network with a route out |
| B. The main worker gets the token and an egress route | No new service | Contradicts ADR-0025 rules 4 and 5; a prompt-injected agent tool path sits next to the bot token with a route out |
| C. Send through agent-proxy | No new route | Contradicts ADR-0025 rule 5 (credential injection and routes for provider hosts only); mixes a second credential into the proxy |
| D. The api process sends | The api already faces the user | The api has no route out either (ADR-0012); sends would run in requests, not jobs, losing retries and idempotency (ADR-0010) |

## Decision

Option A. SRV-EVENTS' `LANES` gains `notify`: queues exactly `notify`, concurrency 1, no start sweep and no sweep
queue (the main lane's sweep still covers stalled `notify` jobs, as it does for `judge`), no start hooks. OPS-DEPLOY
adds `worker-notify`: `reader-server --role worker --lane notify`, the worker's hardening (non-root, read-only root,
tmpfs home, cap-drop ALL, no-new-privileges), networks `core` (Postgres), `otel` and a new `notify-egress` network
(a bridge with a route out; Docker networks do not filter by host, so the host limit is the adapter's fixed base
URL `https://api.telegram.org` and the absence of any agent or user code in the service); it does not join `agentnet`, `sb-*`, `embed` or `obs`, and it never
starts the agent CLI (no `notify` kind calls SRV-AGENT). OPS-CLI's delivery plan gives the declared notification
secrets (SRV-NOTIFY `secret_refs`) to `worker-notify` only. That process resolves them once at start and passes them
to `worker.run(secret_values=…)`, so SRV-EVENTS' payload checks (FR-EVENTS-10) and its canaries cover the token.

## Rejected options — why (numbers)

- **B.** One container would hold both the code-executing agent and a bearer credential with a route to an
  internet host; ADR-0025's finding 1 is exactly that, rated as the reason for the proxy.
- **C.** The proxy would hold two credentials of different trust and route a non-provider host, which rule 5 forbids
  and tests.
- **D.** A request that sends inline has no retry (ADR-0010: "delivery goes through the job queue") and the api has no
  egress.

## Consequences

- Amends ADR-0025 rule 4 (a fourth static service kind: `worker-notify`, holding the DB DSN and the bot token, running
  no agent) and rule 5 (`worker-notify` reaches Postgres, Rotel and, through `notify-egress`, the internet; its code calls only api.telegram.org). Amends ADR-0012's Compose
  layout by one service and one network. OPS-DEPLOY INV-DEPLOY-5 then reads: `egress` has exactly agent-proxy;
  `notify-egress` has exactly `worker-notify`.
- Until OPS-DEPLOY and OPS-CLI implement it, `notify` jobs are queued and not run (no process serves the queue); the
  stage-2 Telegram step cannot pass. SRV-NOTIFY's code and tests do not depend on this ADR.
- Linking latency is bounded by the `notify` lane's own work (a delivery's 30 s at most), not by a compile stage.
- The agent's own Telegram channel (tools/agent/notify.mjs, ADR-0019) uses the same bot today. Two getUpdates
  consumers of one bot conflict (Bot API 409), and `notify.mjs link` takes the last chat that wrote to the bot. A
  separate bot for the product is the clean setup; the owner chooses.

## Open questions

1. Accept option A (a `worker-notify` service with its own egress network)?
2. One bot for both the agent channel and the product, or a new bot for the product (a second token file)?

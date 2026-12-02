---
id: ADR-0042
title: Kernel isolation by a VM boundary on the owner's Mac (apple/container or a dedicated Lima VM), conditional on the kernel-microvm spike (amends ADR-0014)
status: proposed            # the owner decides (H3)
date: 2026-12-03
verified_by: "proposed: the owner's run of spikes/kernel-microvm (summary.json `pick`, the pre-registered rule in its README); then OPS-SANDBOX's isolation tests and SRV-KERNEL's reset tests re-run under the picked runtime; trace-check green"
revisit_when: "proposed: a Virtualization.framework or apple/container escape advisory; apple/container drops a flag the picked configuration uses (--read-only, --tmpfs, --cap-drop, network --internal); the stack moves to a Linux host (gVisor systrap everywhere, Kata where /dev/kvm exists); more than 8 kernel services are declared (idle memory times count exceeds 8 GiB at the rule's 1,024 MiB cap)"
supersedes: []
amends: [ADR-0014]
---

## Context

R18 (docs/research/learning-requirements-2026-12.md, 3.3) asks for microVM-class isolation of the practice kernel. The
kernel runs learner and agent code, and the agent's code derives from uploaded material that may carry prompt
injection (ADR-0014 Context).

**Today.** Every kernel service (`kernel-user-<handle>`, `kernel-verify`, `kernel-agent`, `kernel-pair-1`) is the
`x-kernel` template of deploy/compose.yaml: runc, uid 1000, read-only root, `noexec` tmpfs for `/home/lab` and `/tmp`,
exec tmpfs `/run/evcxr` (ADR-0022), `cap_drop: ALL`, `no-new-privileges`, default seccomp, 2 GiB with swap equal, 2
CPUs, 256 PIDs, one internal network per kernel. All of them share one Linux kernel, Docker Desktop's VM, with
`postgres`, `api`, `worker`, `agent-proxy` and the tmpfs `/run/secrets` of every consumer (ADR-0026). A kernel escape
is therefore guest root next to the database and the provider credential path.

**Why ADR-0014 rejected Firecracker:** "Runs on 1 of the 3 operating systems the owner requires." Since then ADR-0012
item 1 fixes that "v1 runs only on the owner's Mac": an Apple M5 Max, macOS 27.2, Docker Desktop 29.9.2. ADR-0012's
Context still requires macOS, Windows and Linux in the long run, so any VM boundary here is a per-host runtime choice
with the status quo as the portable default, not a replacement of the Compose path.

**What exists now (sources, fetched 2026-12-02 and 2026-12-03):**

| Fact | Source |
| --- | --- |
| apple/container 1.7.1 released 6 Nov (2026); 1.2.0 on 29 Jul; ten releases since; one lightweight VM per container. Homebrew formula `container` 1.7.1 on this host | github.com/apple/container/releases; `brew info container` (2026-12-02) |
| `container run` has `--read-only`, `--tmpfs <path>` (no mount options), `--cap-drop`, `-p [host-ip:]host-port:container-port`, `--no-dns`, `--virtualization` (nested, host and guest support needed). No `no-new-privileges`, swap, PID-limit or restart-policy option is listed. `container network create --internal`: "Restrict to host-only network" | apple/container docs/command-reference.md (main) |
| Lima 2.3.0 (formula); vz is the default VM type on macOS 13.5+; `nestedVirtualization` "supported with vmType vz or krunkit on Apple M3 or later (macOS 15 or later)"; `networkOpts.hostLoopback: false` stops the guest reaching host loopback services through `host.lima.internal`, but "a host service bound to all interfaces is still reachable through the host's LAN IP"; builtin `mounts: []` (the default template mounts the home read-only) | lima-vm/lima templates/default.yaml (master); `brew info lima` |
| gVisor supports x86_64 and ARM64 and needs Linux 5.6+; systrap is the default and "a better choice when running inside a VM"; KVM "runs best on bare-metal setups" | gvisor.dev install guide; gvisor.dev platform guide |
| Docker documents alternative runtimes (runsc, Kata) as containerd shims for Docker Engine; the page says nothing about Docker Desktop | docs.docker.com/engine/daemon/alternative-runtimes |
| Docker Sandboxes run AI coding agents in microVMs through the `sbx` CLI, locally or on Docker's cloud | docs.docker.com/ai/sandboxes |
| Northflank runs Kata with Cloud Hypervisor as its primary sandbox, gVisor where nested virtualization is unavailable (a vendor's blog) | northflank.com/blog/kata-containers-vs-firecracker-vs-gvisor |

Hypotheses (not measured, from the research note 3.3): gVisor inside Docker Desktop is unsupported and its daemon
configuration can reset on a Desktop update; apple/container does not return guest memory until the VM restarts;
OrbStack has no nested KVM. None of the numbers a decision needs (cold start, `import pandas`, cell round trip, idle
memory, isolation) is measured on this host for any VM runtime.

## Options

| Option | Gives | Costs (numbers) |
| --- | --- | --- |
| **A. Status quo**: runc in Docker Desktop's VM | Measured and shipped; `restart: always` and per-kernel internal networks give ADR-0022's reset and routes for free | Shared kernel with Postgres, api, worker and every `/run/secrets` |
| **B. apple/container**, one VM per kernel service | A kernel escape lands in a VM that holds nothing else; the VM boundary coincides with ADR-0022's principal boundary; a reset (PID 1 exit) discards the whole VM, memory included | A second container tool driven by `reader up`; no restart policy, so `reader up` restarts exited kernels; no `no-new-privileges`, PID or swap limit, no tmpfs `noexec`; a host-only network still reaches the host (hypothesis: the spike's canary probe); kernels reached through a published loopback port |
| **C. A Lima vz VM dedicated to kernels**, the same `x-kernel` flags under containerd inside | One kernel boundary between all kernels and the rest of the stack; the full flag set; iptables default-deny inside the VM; nested virtualization (M3+) allows Kata or gVisor-KVM inside later | Kernels still share one guest kernel with each other (ADR-0022's per-principal containers remain the boundary between learners); a long-lived VM of about 3 GiB; more setup (image, iptables) in `reader up` |
| C'. C plus gVisor (systrap) as the runtime inside the VM | A user-space kernel per kernel container on top of C | Unmeasured overhead on `import pandas` and cell round trips (spike arm Cg, optional) |
| D. gVisor (runsc) inside Docker Desktop's VM | No new tool | Not a VM boundary (same guest kernel); unsupported by Docker Desktop and may reset on update (hypothesis) |
| E. Kata or Firecracker in Docker Desktop | VM per container | Needs `/dev/kvm` in Docker Desktop's VM; not available (research note 3.3) |
| F. Docker Sandboxes | microVM per agent session | A tool for one coding-agent session, not a declared long-lived service with ports (docs.docker.com/ai/sandboxes) |

On a Linux VPS later (ADR-0012 item 1): gVisor systrap runs in any VM (platform guide) and stays ADR-0014's "config
switch"; Kata where the VPS exposes KVM. Neither needs B or C.

## Decision

**Conditional on the spike, decided by a rule fixed before any measurement.** `spikes/kernel-microvm/README.md`
pre-registered the rule on 2026-12-02; `client.py summarize` applies it to the owner's run. Each value is the median
over 3 cold starts; A is the baseline measured in the same run.

1. **Isolation.** From inside the kernel, no probe opens: a canary listener on every host IPv4 address (loopback, LAN,
   vmnet bridges), 5432, 443 and every host port Docker publishes for a postgres image, on every host alias
   (`host.docker.internal`, `host.lima.internal`, the vmnet and Lima gateways, the LAN address, the default gateway);
   the compose names `postgres`, `api` and api's fixed address; public TCP and DNS. The canary logs no connection; no
   host path or host-share mount is visible; uid 1000; the root filesystem is not writable.
2. **Cell round trip:** p95 ≤ A's p95 + 25 ms, measured from a Docker Desktop container (the api's path).
3. **`import pandas`:** wall ≤ 1.5 × A's + 0.25 s.
4. **Cold start** to Kernel Gateway ready ≤ 10 s (SRV-KERNEL's reset deadline is 30 s, and every hand-off is a reset).
5. **Idle memory:** host footprint ≤ 1,024 MiB per kernel VM.

**Pick:** B if it passes, else C, else A. C' is reported against the same thresholds and is adopted only by a later
amendment. **No re-roll:** a failing candidate is not re-run until it passes; a changed configuration is a new dated
pre-registration before its run. Until the run exists, A stays in force and nothing shipped changes.

**If B or C is picked**, the kernel leaves Docker Desktop and these hold:

- **Reach.** Each kernel service publishes Kernel Gateway (8888) and its control endpoint (8889) on the host's
  `127.0.0.1` only, on ports fixed in reader.yaml, never on `0.0.0.0`. The api and the worker sit on internal networks
  only, so they do not get a route out. A **forwarder** per kernel service, a Compose service with no secret and no
  code from users, sits on the kernel's existing internal network (`sb-user-<handle>`, `sb-verify`, `sb-agent`,
  `sb-pair-1`) and on one non-internal network, and relays exactly one destination,
  `host.docker.internal:<port>`. ADR-0022's routes (api to user and pair kernels, worker to verify and agent) stay
  topological.
- **Per-kernel token.** A loopback port is reachable by every host process and, through `host.docker.internal`, by
  every Docker Desktop container. So Kernel Gateway's `auth_token`, empty today (`--KernelGatewayApp.auth_token=` in
  sandbox/reader_kernel_entry.py), becomes
  mandatory, one per kernel service, and the control endpoint requires the same token. `reader up` generates it at each
  kernel start, writes it into the kernel's tmpfs before the supervisor starts, and delivers it to the one caller
  through ADR-0026's secret delivery. A token never enters reader.yaml, a log or a trace (ADR-0011).
- **Egress.** The kernel's network denies by default: B on an `--internal` network, C by the VM's iptables rule. Labs
  with `network: allowlist` go through the lab egress proxy of ADR-0014 (OPS-SANDBOX stage 4a, not built yet), placed
  on the kernel's side of the boundary: in B on the host-only network, in C inside the VM with one iptables exception.
  `agent-proxy` is never that proxy: it injects provider credentials (ADR-0025).
- **Reset.** ADR-0022's contract is unchanged: the supervisor exits, a fresh instance starts, the caller sees a new
  nonce. In B, `reader up`'s watcher restarts the exited container, because the CLI has no restart policy; in C, the
  containerd restart policy inside the VM does it.

**Changes, by spec, when B or C is picked** (each a spec revision with its own review, not part of this ADR):

| Spec | Change |
| --- | --- |
| OPS-SANDBOX | The image is unchanged. The supervisor reads a token file at boot, passes it to Kernel Gateway and requires it on `/control/*`. Per-runtime flag tables, with B's missing controls (`no-new-privileges`, PID and swap limits, tmpfs `noexec`) declared as deviations covered by the VM boundary. The isolation tests run under the picked runtime |
| SRV-KERNEL | Kernel addresses come from configuration (the forwarder name and port) instead of the service name; every REST and WebSocket call carries `Authorization: token …`; the 30 s reset deadline now covers a VM boot in B |
| OPS-CLI (`reader up`) | `kernels.runtime: docker \| apple-container \| lima` in reader.yaml, default `docker`; create, start and stop the kernel VMs or the Lima instance with the flags above; generate and deliver the tokens; restart exited kernels (B); `reader doctor` checks the tool, its version and the loopback ports |
| OPS-DEPLOY | With `docker`, unchanged. Otherwise the generated override replaces each kernel service by its forwarder on the same network |

## Rejected options — why (numbers)

- **D.** It keeps the shared guest kernel, so it does not meet R18's VM boundary, and it rests on a configuration
  Docker Desktop does not support (hypothesis, research note 3.3). It is ADR-0014's existing Linux switch, not a Mac
  option.
- **E.** Kata and Firecracker both need `/dev/kvm`, which Docker Desktop's VM does not expose (research note 3.3).
  With C's nested virtualization they become possible inside the Lima VM; that is C's later step, not E.
- **F.** It serves one agent session through `sbx`, not a declared service the api relays to; it also offers cloud
  execution, which ADR-0014 rejected for hosted sandboxes (material leaves the instance).
- **A, B and C** are not rejected here: the spike's rule chooses among them.

## Consequences

- **Easier:** a kernel escape no longer lands next to Postgres and `/run/secrets` (B or C); in B a reset discards the
  VM and its memory with it.
- **Harder:** `reader up` drives a second runtime and its lifecycle; a loopback port per kernel plus a token per kernel
  replaces "reachable only on its internal network"; B gives up three controls the CLI does not offer.
- **Forbidden:** publishing a kernel port on anything but `127.0.0.1`; a kernel port without a token; using
  `agent-proxy` as a lab egress path; mounting any host path into a kernel VM or container.
- **Portability:** `docker` stays the default runtime and the only one on Windows and Linux; the Mac-only runtimes are
  a choice in reader.yaml, so ADR-0012's three-OS requirement still holds.
- **Measured later, not assumed:** the spike's `via_docker` path goes from a Docker Desktop container straight to
  `host.docker.internal:<port>`; the forwarder adds one more relay hop that the spike does not measure. Its round-trip
  cost is measured by the OPS-SANDBOX revision against rule 2's bound before B or C ships.

## Open questions

- **Install the tools.** Arms B and C need `brew install container` and `brew install lima` on the owner's Mac;
  `spikes/kernel-microvm/run.sh` asks before each and prints how to uninstall. The run is the owner's.
- **Host reach from B.** A host-only network reaches the host's bridge address, so every host service bound to
  `0.0.0.0` (on this Mac, several other projects publish ports on all interfaces) would be reachable. If B fails rule 1
  only on that, the next pre-registration is B with a pf anchor that `reader up` installs (needs sudo once); is that
  acceptable?
- **Nested virtualization.** C can be created with `nestedVirtualization: true` (`NESTED=1`), the precondition for Kata
  inside the VM. Measure Kata only if C passes and the owner wants a VM per kernel inside C.

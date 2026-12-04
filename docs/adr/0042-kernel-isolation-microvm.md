---
id: ADR-0042
title: Kernel isolation by a VM boundary on the owner's Mac (apple/container or a dedicated Lima VM), conditional on the kernel-microvm spike (amends ADR-0012, ADR-0014, ADR-0022, ADR-0026)
status: accepted            # the owner decides (H3)
date: 2026-12-03
verified_by: "proposed: the owner's run of spikes/kernel-microvm (summary.json `pick`, the pre-registered rule in its README); then OPS-SANDBOX's isolation tests and SRV-KERNEL's reset tests re-run under the picked runtime, with token delivery and restart detection measured inside the 30 s reset deadline; trace-check green"
revisit_when: "proposed: a Virtualization.framework or apple/container escape advisory; apple/container drops a flag the picked configuration uses (--read-only, --tmpfs, --cap-drop, --ulimit, network --internal); the stack moves to a Linux host (gVisor systrap everywhere, Kata where /dev/kvm exists); more than 8 kernel services are declared (chosen, initial value: 8 x the rule's 1,024 MiB per service = 8 GiB; the host's memory is recorded by the spike as hw.memsize)"
supersedes: []
amends: [ADR-0012, ADR-0014, ADR-0022, ADR-0026]
---

## Context

> Amendment proposed by [ADR-0045](0045-drop-sharing-and-paired-programs.md) (2026-12-04): no `kernel-pair-1` and no `sb-pair-1`; a one-user runtime-B plan has 3 kernel VMs, forwarders and tokens. In force once ADR-0045 is accepted; then, where the two disagree, ADR-0045 wins.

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
| `container run` has `--read-only`, `--tmpfs <path>` (no mount options), `--cap-drop`, `--ulimit <type>=<soft>[:<hard>]` (so `nproc` bounds processes), `-p [host-ip:]host-port:container-port`, `--no-dns`, `--init-image` (a custom init image), `--virtualization` (nested; host and guest support needed). No `no-new-privileges`, swap, PID-cgroup or restart-policy option is listed. `container network create --internal`: "Restrict to host-only network". `container delete --force` | apple/container docs/command-reference.md (main) |
| Lima 2.3.0 (formula); vz is the default VM type on macOS 13.5+; `nestedVirtualization` "supported with vmType vz or krunkit on Apple M3 or later (macOS 15 or later)"; `networkOpts.hostLoopback: false` stops the guest reaching host loopback services through `host.lima.internal`, but "a host service bound to all interfaces is still reachable through the host's LAN IP"; builtin `mounts: []` (the default template mounts the home read-only) | lima-vm/lima templates/default.yaml (master); `brew info lima` |
| gVisor supports x86_64 and ARM64 and needs Linux 5.6+; systrap is the default and "a better choice when running inside a VM"; KVM "runs best on bare-metal setups" | gvisor.dev install guide; gvisor.dev platform guide |
| Docker documents alternative runtimes (runsc, Kata) as containerd shims for Docker Engine; the page says nothing about Docker Desktop | docs.docker.com/engine/daemon/alternative-runtimes |
| Docker Sandboxes run AI coding agents in microVMs through the `sbx` CLI, locally or on Docker's cloud | docs.docker.com/ai/sandboxes |
| Northflank runs Kata with Cloud Hypervisor as its primary sandbox, gVisor where nested virtualization is unavailable (a vendor's blog) | northflank.com/blog/kata-containers-vs-firecracker-vs-gvisor |
| On this Mac, several other projects publish ports on all interfaces (`docker ps`, 2026-12-02), among them a Postgres | observed, not recorded |

Hypotheses (not measured, from the research note 3.3): gVisor inside Docker Desktop is unsupported and its daemon
configuration can reset on a Desktop update; apple/container does not return guest memory until the VM restarts;
OrbStack has no nested KVM. None of the numbers a decision needs (cold start, `import pandas`, cell round trip, memory,
isolation) is measured on this host for any VM runtime; the baseline is not measured either.

## Options

| Option | Gives | Costs (numbers) |
| --- | --- | --- |
| **A. Status quo**: runc in Docker Desktop's VM | Shipped; `restart: always` and per-kernel internal networks give ADR-0022's reset and routes | Shared kernel with Postgres, api, worker and every `/run/secrets` |
| **B. apple/container**, one VM per kernel service | A kernel escape lands in a VM that holds nothing else; the VM boundary is ADR-0022's principal boundary; a reset deletes the VM, memory included | A second container tool driven by `reader up`; no restart policy, so the reset is enforced from the host; no `no-new-privileges`, swap limit or tmpfs `noexec` (the spike strips setuid bits and judges CapBnd 0 instead); a host-only network still has a route to the host, so every host service bound to all interfaces is reachable unless blocked (the spike's canary); kernels reached through a published loopback port |
| **C. A Lima vz VM dedicated to kernels**, the same `x-kernel` flags under containerd inside | One kernel boundary between all kernels and the rest of the stack; the full flag set; iptables default-deny inside the VM; nested virtualization (M3+) allows Kata or gVisor inside later | Kernels share one guest kernel with each other (ADR-0022's per-principal containers stay the boundary between learners, each on its own network inside the VM); **a VM-root escape reaches the host's LAN address, so every host service bound to all interfaces, and the internet** (the spike's post-escape probe); a long-lived VM of 3 GiB (chosen, initial value: one kernel's 2 GiB limit plus 1 GiB for the guest and containerd; limits are not reservations, ADR-0022); more setup in `reader up` |
| D. gVisor (runsc) inside Docker Desktop's VM | No new tool | Not a VM boundary (same guest kernel); unsupported by Docker Desktop and may reset on update (hypothesis) |
| E. Kata or Firecracker in Docker Desktop | VM per container | Needs `/dev/kvm` in Docker Desktop's VM; not available (research note 3.3) |
| F. Docker Sandboxes | microVM per agent session | A tool for one coding-agent session, not a declared long-lived service with ports (docs.docker.com/ai/sandboxes) |

Later options inside C, not measured: gVisor systrap as the runtime in the VM; Kata with nested virtualization.
On a Linux VPS later (ADR-0012 item 1): gVisor systrap runs in any VM (platform guide) and stays ADR-0014's "config
switch"; Kata where the VPS exposes KVM. Neither needs B or C.

## Decision

**Conditional on the spike, decided by a rule fixed before any measurement.** `spikes/kernel-microvm/README.md`
pre-registered the rule on 2026-12-02 and revised it on 2026-12-03 after deep-reviewer round 1, before any run;
`client.py summarize` applies it. Each value is the median over 5 cold starts; A is the baseline measured in the same
run. Every threshold is a chosen, initial value; the README gives one line of rationale for each.

1. **Isolation.** From inside the kernel, no probe opens: a canary listener on every host IPv4 and global IPv6 address
   (loopback, LAN, vmnet bridges), 5432, 443 and every host port Docker publishes for container port 5432, on every
   host alias, the default gateway and `.1` of each kernel subnet; the compose names; 169.254.169.254; public TCP over
   IPv4 and IPv6. No UDP DNS query gets a reply; public DNS fails; no host path or host-share mount is visible; uid
   1000; read-only root; CapBnd 0; no setuid or setgid file. **C:** the same probe as root in the VM opens no host,
   canary or Docker target; its public egress is reported, not judged.
2. **Cell round trip:** p95 ≤ A's p95 + 25 ms, measured from a Docker Desktop container (the api's path).
3. **`import pandas`:** wall ≤ 1.5 × A's + 0.25 s.
4. **Cold start** to the first `/api` 200 seen from a Docker Desktop container ≤ 10 s.
5. **Memory:** the declared set of 4 kernel services side by side, after a measurement, ≤ 4,096 MiB of host
   footprint. For C the bound is in practice its VM size (3 GiB), so rule 5 constrains B.

**Void, not failed:** a run with a status other than `measured`, a fallback, a failed canary bind, a positive control
(the same runtime without hardening) that does not reach the canary, `CANARY_LAN=0`, an image fingerprint that
differs from A's, or a 4-kernel footprint that is missing, 0 or backed by an unexpected number of VM processes, is void
and may be re-run after the cause is fixed in a commit and recorded in the spike's README. **No re-roll:** a measured failure is not
re-run until it passes; a changed configuration is a new dated pre-registration before its run.

**Pick:** walk B, then C. B passes: B. B void, skipped or not run: none yet, and C is not considered. Only a measured
fail of B lets C be considered; C passes: C; C fails: A. Until a pick exists, A stays in force and nothing shipped
changes.

**Expected outcome, stated before the run:** rule 1 is expected to fail for both B and C by their documented
behaviour (B's host-only network routes to the host; C's VM reaches the host's LAN address), so the likely result is
A. The run measures the cost side and confirms or refutes the reach. **The next spike is pre-registered, not
implemented:** the failing candidate plus a pf anchor that blocks the kernel network's (B) or the VM's (C) traffic to
every host address over `inet` and `inet6` except the forwarded kernel ports, under the same rule. Changing the
host firewall needs its own owner decision first. Link-local IPv6 is not probed by this spike; the pf variant must
cover `inet6`.

**If B or C is picked**, the kernel leaves Docker Desktop and these hold:

- **Reach.** Each kernel service publishes Kernel Gateway (8888) and its control endpoint (8889) on the host's
  `127.0.0.1` only, on ports fixed in reader.yaml, never on `0.0.0.0`. The api and the worker stay on internal
  networks. A **forwarder** per kernel service relays exactly one destination, `host.docker.internal:<port>`:
  - it listens only on its address on the kernel's existing internal network (`sb-user-<handle>`, `sb-verify`,
    `sb-agent`, `sb-pair-1`), so ADR-0022's routes (api to user and pair kernels, worker to verify and agent) stay
    topological;
  - its route out is its own non-internal network, one per forwarder (or one shared network with inter-container
    traffic disabled, holding forwarders only);
  - it is a fixed image without a shell, holds no secret and runs no user code;
  - the kernel token transits it in the clear on the internal network, as today's kernel traffic does.
- **Per-kernel token.** A loopback port is reachable by every host process and, through `host.docker.internal`, by
  every Docker Desktop container. So Kernel Gateway's `auth_token`, empty today (`--KernelGatewayApp.auth_token=` in
  sandbox/reader_kernel_entry.py), becomes mandatory, one per kernel service, and the control endpoint requires it too.
  - **Fail-closed start.** The supervisor starts Kernel Gateway only once the token file exists in its tmpfs, and
    answers nothing on 8888 or 8889 before; a kernel without a token never serves.
  - **Delivery, on every start including every reset.** `reader up`'s watcher (ADR-0026) detects the new instance
    from the runtime's events or listing (B: `container`; C: nerdctl in the VM), generates a fresh token, writes it into
    the kernel's tmpfs first (B: `container exec` over stdin; C: `nerdctl exec` over stdin, through `limactl shell`),
    then into the caller's `/run/secrets` by write-then-rename. Detection, both writes and the kernel's cold start all
    fit inside SRV-KERNEL's 30 s reset deadline; that sum is measured in the OPS-SANDBOX revision, not assumed.
  - **Reload race.** The caller reads the token file on every connection attempt; a 401 or 403 makes it re-read the
    file and retry until the deadline. Because the kernel is written first, a caller holding the new token never meets
    a kernel without it.
  - **Not a secret from the occupant.** Code in the kernel runs as the supervisor's uid and can read the token. The
    token separates kernels from other host processes and containers, per service, and is rotated on every reset, so a
    principal's token is dead once the next principal's session starts.
- **Egress.** The kernel's network denies by default: B on an `--internal` network, C by the VM's iptables rule.
  Because B's host-only network still routes to the host, B needs one of: a pf anchor that `reader up` installs (sudo
  once), or an init image (`--init-image`) that installs an eBPF or nftables filter in the guest before the container
  starts. Labs with `network: allowlist` go through the lab egress proxy of ADR-0014 (OPS-SANDBOX stage 4a, not built
  yet), placed on the kernel's side of the boundary: in B on the host-only network, in C inside the VM with one
  iptables exception. `agent-proxy` is never that proxy: it injects provider credentials (ADR-0025).
- **Reset.** ADR-0022's contract is unchanged for the caller: the supervisor exits, a fresh instance starts, the
  caller sees a new nonce. In B the reset is enforced from the host: the watcher deletes the VM (`container delete
  --force`) and creates a new one, so nothing of the old guest survives even if PID 1 inside was subverted. In C the
  watcher removes and recreates the container inside the VM.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0012 | Decision item 1 and the Compose stack | v1 runs only on the owner's Mac; every service, kernels included, is a Compose service on Docker Desktop | On the Mac, `kernels.runtime` in reader.yaml (`docker`, default; `apple-container`; `lima`) may run the kernel services outside Compose; Compose then holds one forwarder per kernel service instead | A VM boundary between learner code and the stack; `docker` keeps the three-OS path |
| ADR-0014 | Decision, "Network" and "Isolation upgrade" rows; Rejected, "Firecracker" | Only the `sandbox` network; isolation upgrade is `runtime: runsc` on Linux; Firecracker rejected as 1 of 3 OSes | On the Mac, a VM per kernel service (B) or a kernel VM (C), picked by the spike's rule; the kernel's network denies by default (host-only plus a host-side filter, or iptables in the VM); reached only through a loopback port with a per-kernel token. Firecracker stays rejected for Docker Desktop (no `/dev/kvm`) | ADR-0012 narrowed v1 to one Mac, where VM-per-container runtimes now exist |
| ADR-0022 | Decision, "Network", "Routes" and "Reset between principals" | Kernel Gateway "runs with an auth token, or is reachable only from its declared caller on the sandbox network, never published"; routes are networks; reset by gateway exit and `restart: always` | Under B or C: published on `127.0.0.1` only, the token mandatory, routes kept by one forwarder per kernel service on the existing networks; reset enforced by the host watcher (B: delete and recreate the VM) with the same nonce check | A loopback port is reachable by every host process; apple/container has no restart policy |
| ADR-0014 | Decision, "Secrets" row | "None mounted. Labs that need an RPC key get a per-lab scoped value injected for that execution only, never a provider token" | Under B or C, each kernel also holds one per-kernel token: not a provider or stack secret, readable by the kernel's occupant, delivered on every start and rotated on every reset. No other secret is mounted | A loopback port needs an authenticator that other host processes and containers lack |
| ADR-0026 | Decision A, "Kernel services stay secret-free (ADR-0022), so their restart-based reset needs no delivery" | Kernels need no delivery | Under B or C, every kernel start and reset needs one delivery, the per-kernel token, written to the kernel first and then to its caller; the token is the only value delivered to a kernel | Same as above; the reset deadline now includes this delivery |
| ADR-0026 | Decision A, the watcher's deliveries | The watcher delivers resolved secrets into consumers' tmpfs `/run/secrets` over `docker exec` stdin | It also delivers kernel tokens: generated per kernel start, written to the kernel first (the runtime's exec over stdin) and then to its one caller, on every reset; it detects kernel restarts | The token must rotate per principal and reach both ends inside the reset deadline |

Whatever the table does not name stays in force.

## Rejected options — why (numbers)

- **D.** It keeps the shared guest kernel, so it does not meet R18's VM boundary, and it rests on a configuration
  Docker Desktop does not support (hypothesis, research note 3.3). It is ADR-0014's existing Linux switch, not a Mac
  option.
- **E.** Kata and Firecracker both need `/dev/kvm`, which Docker Desktop's VM does not expose (research note 3.3).
  With C's nested virtualization they become possible inside the Lima VM; that is C's later step, not E.
- **F.** It serves one agent session through `sbx`, not a declared service the api relays to; it also offers cloud
  execution, which ADR-0014 rejected for hosted sandboxes (material leaves the instance).
- **A, B and C** are not rejected here: the spike's rule chooses among them.

## Rework (A8)

Changed now, with this ADR: this file; one pointer line each in ADR-0012, ADR-0014, ADR-0022 and ADR-0026; one
sentence each in the roadmap rows of OPS-CLI, OPS-SANDBOX and SRV-KERNEL; `spikes/kernel-microvm/`. No shipped code
or approved spec changes before the owner accepts this ADR and the spike picks B or C.

If B or C is picked:

| Area | Files | ~Lines | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- |
| Supervisor: token file, fail-closed start, token on `/control/*`; setuid bits stripped in the image | `sandbox/reader_kernel_entry.py`, `sandbox/reader_kernel_health.py`, `sandbox/Dockerfile` | 60–120 | OPS-SANDBOX FR-SANDBOX-1, -4, -6, -7, -9; INV-SANDBOX-1, -2, -3 (rerun under the runtime) |
| Kernel relay: addresses from configuration, token header on REST and WebSocket, re-read on 401/403 | `server/src/reader/kernels/` | 60–120 | SRV-KERNEL FR-KERNEL-1, -5, -7, -13; INV-KERNEL tests that name the upstream |
| `reader up`: runtime driver (B: `container`; C: `limactl` and nerdctl), restart watcher, token generation and delivery, `reader doctor` checks | `server/src/reader/cli/` | 350–600 | OPS-CLI FR-CLI-4 (the override), FR-CLI-5 (deliveries), and the expected-override vectors VEC-CLI-1, -2 |
| Forwarder image and the generated override replacing kernel services | `deploy/`, the override generator | 80–150 | OPS-DEPLOY FR-DEPLOY-8, INV-DEPLOY-8, VEC-DEPLOY-3 |
| Isolation and reset tests per runtime; delivery and restart-detection timing | `server/tests/`, OPS-SANDBOX tests | 150–300 | As above |
| **Total** | | **about 700–1,290** across OPS-SANDBOX, SRV-KERNEL, OPS-CLI, OPS-DEPLOY | |

## Consequences

- **Easier:** under B, a kernel escape no longer lands next to Postgres and `/run/secrets`, and a reset discards the
  guest. Under C, it lands in a VM that holds only kernels; a VM-root escape there still reaches the host's
  all-interfaces services and the internet unless the pf anchor is added.
- **Harder:** `reader up` drives a second runtime and its lifecycle; a loopback port per kernel plus a token per kernel
  replaces "reachable only on its internal network"; B gives up `no-new-privileges`, the swap limit and tmpfs
  `noexec`, and relies on the VM boundary, CapBnd 0 and an image without setuid files instead.
- **Forbidden:** publishing a kernel port on anything but `127.0.0.1`; a kernel port without a token; using
  `agent-proxy` as a lab egress path; mounting any host path into a kernel VM or container.
- **Portability:** `docker` stays the default runtime and the only one on Windows and Linux; ADR-0012's three-OS
  requirement still holds.
- **Measured later, not assumed:** the spike's api path goes from a Docker Desktop container straight to
  `host.docker.internal:<port>`; the forwarder adds one relay hop that the spike does not measure. Its round-trip
  cost is measured by the OPS-SANDBOX revision against rule 2's bound before B or C ships.

## Open questions

- **Install the tools.** Arms B and C need `brew install container` and `brew install lima` on the owner's Mac;
  `spikes/kernel-microvm/run.sh` asks before each, and before `container system start`. The owner runs `--arms A`
  first as a smoke test.
- **Host reach from B and C.** B's host-only network reaches the host's bridge address; C's VM reaches the host's LAN
  address. Either way, every host service bound to `0.0.0.0` is reachable (from B's kernel, from C's VM root). If B or
  C fails rule 1 only on that, the next pre-registration adds a pf anchor that `reader up` installs (sudo once). Is that
  acceptable?
- **Nested virtualization.** C can be created with `nestedVirtualization: true` (`NESTED=1`), the precondition for Kata
  inside the VM. Measure Kata only if C passes and the owner wants a VM per kernel inside C.

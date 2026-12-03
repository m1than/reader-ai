# Spike: kernel-microvm — RESULT

## pf variant (2026-12-04): pick = B with the host pf anchor

Run 2026-12-03T20:36Z (agent, `--pf`, harness 1a3d571d, spike tree clean), pre-registered in the README ("pf
variant", revised after the void run 20:10Z). **B passes every rule.**

| Arm | Cold start | Round trip p50 / p95 | `import pandas` | `import numpy` | 4 kernels | Isolation |
| --- | --- | --- | --- | --- | --- | --- |
| A (baseline, same run) | 1.75 s | 45.0 / 47.0 ms | 0.33 s | 0.15 s | 415 MiB | baseline |
| B + pf anchor | 2.88 s | 4.4 / 5.7 ms | 0.29 s | 0.08 s | 2,252 MiB (4 VMs) | **pass**: no probe open, no canary connection outside the control |

- Against the rule: p95 5.7 ≤ 47.0 + 25 ms; pandas 0.29 ≤ 1.5 × 0.33 + 0.25 = 0.74 s; cold 2.88 ≤ 10 s; 2,252 ≤
  4,096 MiB.
- Evidence that pf, not something else, closed B's probes: the link-local check from B's network opened before pf
  (`llcheck=open`) and again after `pf down` (`llcheck_after=open`); at the end the anchor held exactly its four rules
  with pf enabled, and dropped 4,128 IPv4 packets from B's subnet, 33 from its ULA prefix and 197 more on its bridge;
  the bridge carried B's gateway at every start (`raw/B-<i>-bridge.txt`). The positive control on the default network,
  after `pf down`, opened the canary on the LAN, gateway and vmnet addresses.
- **Host load.** The run shared the Mac with six agents running test suites, so both arms are slower than in the
  earlier runs (A's cold start 1.75 s against 0.85 s; pandas 0.33 s against 0.24 s). The rule compares B with A of the
  same run; B's margins are wide on every rule.
- **Reported, not judged:** the holder's footprint (`raw/B-holder-idle.json`, 15,555 MiB) is contaminated: a second
  Virtualization.framework process started in its window (Docker Desktop's VM, PID 90025), so the holder's own cost is
  not measured. From the first B run, one idle VM is about 400 MiB.
- **pf after the run.** The anchor is empty, but `pfctl -s info` still shows pf enabled (since about 20:13Z). The
  helper releases only its own reference, so another holder keeps pf on; with an empty anchor and macOS's own rules
  that is the default pass. Which holder it is needs root to see (`sudo pfctl -s References`).

**What a shipped B needs (findings of this variant, for the ADR-0042 implementation):**
- **One bridge, reassigned.** apple/container 1.7.1 hands `bridge100` to a default-network (NAT) VM when one starts and
  detaches the host-only network's VMs from it (reproduced 2026-12-04: the kernel VM lost all connectivity; two
  host-only networks coexist on bridge100 and bridge101). Any default-network VM, `container build`'s builder
  included, would cut the kernels off and leave the anchor's `on bridgeN` rule on the wrong network. A shipped B needs
  either no default-network VM on the host while kernels run, enforced by `reader up` and `reader doctor`, or the
  bridge rule re-derived on every kernel start; the two source rules follow the subnet regardless.
- **A bridge holder or equivalent.** vmnet creates the bridge only while a VM is attached, so the anchor has to be
  loaded after the first VM of the network starts and before any kernel serves, or re-derived per start.
- **Kernel-to-kernel reach** on one shared host-only network was not probed; ADR-0022's per-principal boundary needs
  one network per kernel service (coexistence measured above) or a measured block.
- **pf ownership.** `reader up` installs the anchor through a root-owned helper (sudo once), as this spike did.

The first run's sections follow.

**Question (ADR-0042):** would a VM boundary per kernel, either apple/container (B, one VM per container) or a Lima vz VM
(C), give isolation from the host at a cost within the pre-registered rule (README), against today's `x-kernel` runc
container (A)?

**Verdict: pick = status quo.** Both candidates fail rule 1 (isolation) on host reach only; both pass rules 2 to 5
(cost). This matches the expected outcome stated before the runs. The pf-anchor variant pre-registered in the README is
the next spike; it changes the host firewall, so it needs its own owner decision first.

- **B: fail** (run 2026-12-03T18:29Z, harness 56cd9573). From the kernel, under every B flag and the `--internal`
  network, TCP opens on the host's LAN address, the vmnet bridge gateway (192.168.128.1) and the host's IPv6 ULA
  address: the canary port, 443, and 56098 (one of the probed Postgres ports). The canary logged 96 connections
  outside the positive control.
- **C: fail** (run 2026-12-03T09:26Z, harness 776e3847). The kernel container's own probes are all closed, but VM
  root opens the canary port, 443 and 56098 on the host's LAN address (10 canary connections outside the control).
  The rule judges VM-root reach, because the VM's root is one container escape away from the kernel.
- **A** was measured as the baseline in both runs with the same image fingerprint (`0738fd65…`). Its one isolation
  note, a reply from Docker's embedded resolver 127.0.0.11, is not judged for A.

Only C's fail and B's fail are results; earlier runs were void and are listed with their fixes in the README run log.
C's run used the harness before the canary-settle fix, which changes only how the canary binds; C's run had no bind
failure and no other void condition.

## Setup

| Item | Value |
| --- | --- |
| Host | Apple M5 Max, 36 GiB, macOS 27.2; Docker Desktop 29.9.2; `container` 1.7.1; Lima 2.3.0 |
| Image | `reader-kmv:spike` (Kernel Gateway, Python kernel, numpy, pandas), the same fingerprint in every arm |
| Per arm | 5 cold starts, 200 cell round trips per start over the api's path, `import pandas` and `import numpy` in a fresh kernel, then 4 kernels together for the footprint |
| Flags | A and C: today's `x-kernel` flags (README). B: the subset the `container` CLI offers (no `no-new-privileges`, swap limit, tmpfs options or PID cgroup; `--ulimit nproc` instead) |
| Isolation probes | TCP to every host and Docker-network address on the canary port, 443 and the Postgres ports; IPv6; UDP DNS; for C also from VM root; a positive control that must open the canary |

## Results

Medians over 5 starts; ranges in `summary.json` of each run.

| Arm | Cold start | Round trip p50 / p95 | `import pandas` | `import numpy` | 4 kernels | Isolation |
| --- | --- | --- | --- | --- | --- | --- |
| A (runc, baseline; run 2) | 0.85 s | 44.9 / 48.6 ms | 0.24 s | 0.08 s | 387 MiB (container usage) | baseline |
| B (apple/container) | 1.56 s | 2.8 / 3.5 ms | 0.16 s | 0.05 s | 2,216 MiB (VM footprint, 4 VMs) | **fail** |
| C (Lima vz + nerdctl) | 1.26 s | 48.5 / 51.2 ms | 0.12 s | 0.07 s | 2,714 MiB (VM footprint, 1 VM) | **fail** (VM root) |

Against the rule, using each run's own A (A's p95 48.9 ms and pandas 0.24 s in C's run):

| Rule | Limit | B | C |
| --- | --- | --- | --- |
| 2. round trip p95 ≤ A + 25 ms | ≈ 73.6 / 73.9 ms | 3.5 ms, pass | 51.2 ms, pass |
| 3. pandas ≤ 1.5 × A + 0.25 s | ≈ 0.61 / 0.61 s | 0.16 s, pass | 0.12 s, pass |
| 4. cold start ≤ 10 s | 10 s | 1.56 s, pass | 1.26 s, pass |
| 5. 4-kernel footprint ≤ 4,096 MiB | 4,096 MiB | 2,216 MiB, pass | 2,714 MiB, pass |

## What this means

- Neither VM boundary, as configured, keeps a kernel off the host's network. A VM is not by itself the egress
  boundary ADR-0042 needs; a host firewall rule would have to be.
- The cost of a VM per kernel is small on this Mac: about 0.7 s more cold start, and about 550 MiB per kernel for B.
  B's round trip is faster than A's because its published port skips Docker Desktop's network path. A's ~45 ms is
  that path, not the kernel.
- One observation beyond the rule: from A's internal Docker network nothing on the host opened; from B and C the
  host's listening services did (443 and 56098 among them). Today's A setup is the tighter one for host reach.

## Not measured

- Kernel startup under host load, more than 4 kernels, and Docker Desktop's own footprint (reported per run, not judged).
- Whether a pf anchor closes B's or C's host reach (the next spike, own owner decision).
- Why B's first start in the 12:3xZ run never became ready (unexplained; every later B start was ready).

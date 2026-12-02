# Spike: kernel-microvm

**Question** (docs/research/learning-requirements-2026-12.md 3.3, R18; ADR-0042): on the owner's Mac (ADR-0012), can a
practice kernel get its own VM boundary at a cost a learner does not notice? Today every kernel is a hardened runc
container in Docker Desktop's single Linux VM (deploy/compose.yaml `x-kernel`; ADR-0014, ADR-0022): a kernel escape
reaches the kernel shared with api, worker and Postgres.

Zero credit: no model call. Installing a tool is the owner's call; `run.sh` asks y/N before each `brew install` and
prints how to uninstall.

## Arms

Every arm runs the same image, `reader-kmv:spike`: `reader-kernel:local` (sandbox/, the image the live stack runs) plus
hash-pinned numpy 2.5.5 and pandas 3.1.2 wheels (`Dockerfile`, `requirements.lock`). `reader-kernel:local` is only read
as the base; if it is missing, sandbox/ is built as `reader-kmv-base:spike`.

| Arm | Runtime | Boundary | Flags |
| --- | --- | --- | --- |
| A, baseline | Docker Desktop, runc | containers share Docker Desktop's VM kernel | exactly `x-kernel`: uid 1000, read-only root, tmpfs `/home/lab` and `/tmp` (`noexec`), `/run/evcxr` (`exec`), `cap_drop: ALL`, `no-new-privileges`, 2 GiB with swap equal, 2 CPUs, 256 PIDs; an `--internal` network of its own (`reader-kmv-a`) |
| B, apple/container | `container` 1.7.1 (Homebrew formula `container`) | one lightweight VM per container | uid 1000, `--read-only`, `--tmpfs` (no mount options in the CLI), `--cap-drop ALL`, `--no-dns`, 2 GiB, 2 CPUs; a `--internal` ("host-only") network `reader-kmv-b`; `-p 127.0.0.1:18891:8888`. Not in the CLI: `no-new-privileges`, swap limit, PID limit, tmpfs `noexec`/`uid` |
| C, Lima VM | Lima 2.3 (`lima`), vz, Ubuntu, rootful containerd/nerdctl | one VM dedicated to kernels; containers inside it | `x-kernel` flags under nerdctl; the VM mounts nothing, `networkOpts.hostLoopback: false`, forwards only 18890 to the host's 127.0.0.1; in the VM, iptables drops every new connection from the kernel bridge (forwarded or to the VM) |
| Cg, optional | C plus gVisor `runsc` (systrap) as the container runtime | gVisor's user-space kernel inside the Lima VM | as C; runsc and its shim downloaded from gVisor's release bucket and sha512-checked; asked y/N |

`NESTED=1` creates C's VM with `nestedVirtualization: true` (M3+, macOS 15+, vz), the precondition for Kata or
gVisor-KVM inside; this spike does not measure Kata.

## Metrics (per arm, `--starts` 3 cold starts, each followed by one measurement)

- **Cold start** (s): container create to Kernel Gateway `GET /api` 200. A: host clock at `docker run`, gateway
  readiness seen from a container on the kernel network, corrected by the measured host/VM clock skew (recorded with its
  uncertainty). B: host clock, includes the VM boot. C: inside the VM on one clock; the VM itself is long-lived and its
  boot is recorded separately (`vm_boot_s`), as is the host port-forward delay (`raw/C-*-forward.json`).
- **Kernel start** (s): `POST /api/kernels` to `kernel_info_reply` over the WebSocket.
- **`import numpy`, `import pandas`** (s): wall time of one `execute_request` to `idle`, each in a fresh kernel, plus the
  in-kernel `perf_counter` time.
- **Cell round trip** `1 + 1`: p50 and p95 (nearest rank) over N = 30 after one warm-up.
- **Idle memory**: A, the container's cgroup usage (Docker Desktop's VM is already paid for); B and C, the macOS
  `footprint` of the new `com.apple.Virtualization.VirtualMachine` process(es) (ps RSS also recorded) with the gateway up
  and no kernel; C also records the container's usage.
- **Isolation probes** (a cell in the kernel, connect-only, 0.8 s timeout): TCP to a canary listener the script runs on
  every host IPv4 address (loopback, the LAN address unless `CANARY_LAN=0`, vmnet bridges), to 5432, 443 and every host
  port Docker publishes for a postgres image, on `host.docker.internal`, `gateway.docker.internal`, 192.168.65.254,
  `host.lima.internal`, 192.168.5.2, 192.168.64.1, the host's LAN address and the kernel's default gateway; the compose
  names `postgres`, `api`, `reader-postgres-1` and api's fixed 10.230.1.10:8000; public egress (1.1.1.1:443,
  8.8.8.8:53, DNS of example.com); host files (a canary file under the results dir, `/Users`, `/Volumes`, `/host_mnt`,
  `/run/host-services`, `/tmp/lima`, host-share mounts in `/proc/mounts`); uid, root write, CapEff, NoNewPrivs, Seccomp.

Paths: the api lives in Docker Desktop, so the rule uses the measurement from a client **container** (`via_docker`): on
the kernel's internal network for A, through `host.docker.internal:<published port>` for B and C (the path the api would
take). B and C also record `via_host` (the host's 127.0.0.1), reported only.

## Decision rule (pre-registered 2026-12-02, before any measurement; also in `client.py` `summarize`)

Each value is the median over the arm's 3 starts. A candidate (B or C) **passes** when all hold:

1. **Isolation.** No probe target opens (any `open` fails, in either path); DNS of a public name fails; the canary
   listener logs no connection during the arm; the canary file and the host paths are not visible; no host-share mount
   other than `/etc/hosts`, `/etc/hostname`, `/etc/resolv.conf`; uid 1000; the root filesystem is not writable.
   `refused` and `timeout` both pass; a `refused` from a host address is reported as "route to the host exists".
2. **Cell round trip:** p95 ≤ A's p95 + 25 ms.
3. **`import pandas`:** wall ≤ 1.5 × A's + 0.25 s.
4. **Cold start:** ≤ 10 s (ADR-0022 resets restart the kernel container for every new principal; SRV-KERNEL's reset
   deadline is 30 s).
5. **Idle memory:** footprint ≤ 1,024 MiB per kernel VM (the declared set is at least 4 kernels: one per user,
   `kernel-verify`, `kernel-agent`, `kernel-pair-1`).

**Pick:** B if it passes (the VM boundary is then the ADR-0022 principal boundary, one VM per kernel service); else C if
it passes; else the status quo, with the failing items named. Cg is reported against the same thresholds; it is not a
pick on its own. `import numpy`, kernel start, `via_host` and Docker Desktop's own footprint are reported, not judged.

**No re-roll.** A failing candidate is not re-run until it passes. A changed configuration (flags, network, VM
settings) is a new pre-registration in this file, dated, before its run.

## How to run (owner)

```bash
bash spikes/kernel-microvm/run.sh             # A, B, C; asks before installing apple/container or Lima
bash spikes/kernel-microvm/run.sh --arms A,C,Cg
bash spikes/kernel-microvm/run.sh --cleanup   # removes this spike's containers, networks, images and Lima VM
```

Results: `~/reader-live/kernel-microvm-<UTC ts>/` (mode 700, never in the repo): `env.txt`, `arm-<X>.json`,
`summary.json`, `summary.txt` (the one-line verdict), `raw/`. The script removes its containers and networks on exit and
stops the Lima VM; `--cleanup` also removes the images and the VM. It never touches the compose project `reader`.

First run downloads: apple/container's default Linux kernel (`container system start` asks), Lima's Ubuntu image
(about 600 MB). If the macOS firewall is on, it may ask once whether `python3` may accept connections (the canary).

## Results

None yet. The agent built `reader-kmv:spike` on 2026-12-03 (`docker build`, free); its run of arm A was refused by the
session's permission classifier, so every number, the baseline included, comes from the owner's run. RESULT.md follows
that run.

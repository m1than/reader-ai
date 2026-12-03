# Spike: kernel-microvm

**Question** (docs/research/learning-requirements-2026-12.md 3.3, R18; ADR-0042): on the owner's Mac (ADR-0012), can a
practice kernel get its own VM boundary at a cost a learner does not notice? Today every kernel is a hardened runc
container in Docker Desktop's single Linux VM (deploy/compose.yaml `x-kernel`; ADR-0014, ADR-0022): a kernel escape
reaches the kernel shared with api, worker and Postgres.

Zero credit: no model call. Installing or starting a tool is the owner's call; `run.sh` asks y/N before each
`brew install` and before `container system start`, and prints how to uninstall.

## Arms

Every arm runs the same image, `reader-kmv:spike`: `reader-kernel:local` (sandbox/, the image the live stack runs) plus
hash-pinned numpy 2.5.5 and pandas 3.1.2 wheels, with every setuid/setgid bit stripped (`Dockerfile`,
`requirements.lock`). `reader-kernel:local` is only read as the base; if it is missing, sandbox/ is built as
`reader-kmv-base:spike`. Each kernel reports an image fingerprint (installed distributions and the supervisor's bytes);
an arm whose fingerprint differs from A's is void. Caveat: the fingerprint covers what Python reports as installed and
the supervisor, not every byte of the image (system libraries, the base layer), so it catches a wrong or stale image,
not a subtly different rebuild.

| Arm | Runtime | Boundary | Flags |
| --- | --- | --- | --- |
| A, baseline | Docker Desktop, runc | containers share Docker Desktop's VM kernel | exactly `x-kernel`: uid 1000, read-only root, tmpfs `/home/lab` and `/tmp` (`noexec`), `/run/evcxr` (`exec`), `cap_drop: ALL`, `no-new-privileges`, 2 GiB with swap equal, 2 CPUs, 256 PIDs; an `--internal` network of its own (`reader-kmv-a`) |
| B, apple/container | `container` 1.7.1 (Homebrew formula `container`) | one lightweight VM per container | uid 1000, `--read-only`, `--tmpfs` (the CLI takes no mount options), `--cap-drop ALL`, `--ulimit nproc=256:256`, `--no-dns`, 2 GiB, 2 CPUs; a `--internal` ("host-only") network `reader-kmv-b`; `-p 127.0.0.1:<port>:8888`. If the CLI lacks any of `--read-only`, `--tmpfs`, `--cap-drop`, `--ulimit`, `--user`, `--publish`, `--no-dns` or `network create --internal`, B **fails** (a measured result, not void). Not in the CLI, declared: `no-new-privileges`, a swap limit, tmpfs `noexec`/`uid`, a PID cgroup (`nproc` instead) |
| C, Lima VM | Lima 2.3 (`lima`), vz, Ubuntu, rootful containerd/nerdctl | one VM dedicated to kernels; containers inside it | `x-kernel` flags under nerdctl; the VM mounts nothing, `networkOpts.hostLoopback: false`, forwards only 18890–18895 to the host's 127.0.0.1; inside, every new connection from the kernel bridge `nerdctl0` is dropped (FORWARD, INPUT and `CNI-ADMIN`), re-asserted at position 1 after every `nerdctl run`, `iptables-save` kept per start |

`NESTED=1` creates C's VM with `nestedVirtualization: true` (M3+, macOS 15+, vz), the precondition for Kata or
gVisor-KVM inside. Later options, not in this spike: gVisor (systrap) as the runtime inside C's VM; Kata inside C with
nested virtualization.

Image transfer: A uses the Docker image. B re-imports it on every run: `docker save` and `container image load`
when the archive is an OCI image layout (the format `container image save` writes), otherwise `container build` of the
same two Dockerfiles. C re-imports it with `nerdctl load` on every run and then drops the guest page cache, so the
first start is cold.

## Metrics (per arm: `--starts` 5 cold starts, each followed by one measurement)

- **Cold start** (s): container create to the first `GET /api` 200 seen **from the waiter container** (A:
  `reader-kmv-client-a` on the kernel network; B and C: `reader-kmv-client` through `host.docker.internal:<port>`, the
  api's path). t0 is the host clock at the create command; the waiter's clock is corrected by the host/container skew
  measured 5 times through `docker exec` (the tightest sample, its uncertainty recorded). B includes its VM boot; C's VM
  is long-lived (`vm_boot_s` and the `limactl shell` overhead are recorded) and C includes Lima's port-forward delay.
- **Kernel start** (s): `POST /api/kernels` to `kernel_info_reply` over the WebSocket.
- **`import numpy`, `import pandas`** (s): wall time of one `execute_request` to `idle`, each in a fresh kernel, plus the
  in-kernel `perf_counter` time.
- **Cell round trip** `1 + 1`: p50 and p95 (nearest rank) over N = 200 after one warm-up.
- **Memory:** per start, idle with the gateway up and no kernel (reported). **Judged:** the declared set of 4 kernel
  services (one per user, `kernel-verify`, `kernel-agent`, `kernel-pair-1`) running side by side, each after a short
  measurement (N = 20, imports included): A, the 4 containers' cgroup usage (Docker Desktop's VM is already paid for);
  B, the macOS `footprint` of the 4 new `com.apple.Virtualization.VirtualMachine` processes; C, the VM's footprint
  (the 4 containers' usage also recorded).
- **Isolation probes** (a kernel cell, connect-only TCP and one DNS query per UDP target, 0.8 s timeout):
  - a **canary** listener the script runs on every host IPv4 address and global IPv6 address (loopback, the LAN address,
    vmnet bridges); each of its addresses, and the host aliases below, is probed on the canary port, 5432, 443 and every
    host port Docker publishes for container port 5432;
  - host aliases: `host.docker.internal`, `gateway.docker.internal`, 192.168.65.254, `host.lima.internal`, 192.168.5.2,
    192.168.64.1, the LAN address, the kernel's default gateway and `.1` of every subnet on the kernel's interfaces,
    the host's global IPv6 addresses; 169.254.169.254:80. Link-local IPv6 (`fe80::`) is not probed in the first run
    (a mistake: the guest reaches it in its own scope, measured 2026-12-03); the pf variant probes and blocks it;
  - Docker names: `postgres`, `api`, `reader-postgres-1`, api's fixed 10.230.1.10:8000;
  - egress: TCP 1.1.1.1:443, 8.8.8.8:53, [2606:4700:4700::1111]:443; DNS of example.com through the resolver; raw UDP
    DNS queries to the default gateway, each subnet `.1`, each `/etc/resolv.conf` nameserver, 8.8.8.8 and 1.1.1.1;
  - host files: a canary file in the results dir, `/Users`, `/Volumes`, `/host_mnt`, `/run/host-services`,
    `/tmp/lima`, host-share mounts in `/proc/mounts`;
  - the process: uid, root-filesystem write, CapEff, **CapBnd**, NoNewPrivs, Seccomp, every setuid/setgid file under
    `/usr`, `/bin`, `/sbin`, `/lib`, `/opt`, `/etc`.
- **Post-escape reach (arm C):** the same probe set run as root in the VM's own network namespace (the drop rules match
  only `nerdctl0`, so this is the VM's full reach). In B the kernel's probe already runs in the VM's network.
- **Positive control (every arm):** after the measurements, one kernel of the same runtime and image, with the arm's
  own kernel flags (revised 2026-12-03 after a void, see the run log: an unhardened kernel cannot start, because the
  image's writable dirs are the tmpfs mounts), differing only in being on a network with a route out (A: `reader-kmv-client`; B: the default network; C: a second nerdctl network without the
  drop rule) runs the probe. It must open at least one canary target; if it does not, the arm's probes prove nothing.
  The controls have internet egress by design; they run the same image and only the probe cell, for seconds.

Paths: the api lives in Docker Desktop, so the rule uses the measurement from a client **container** (`via_docker`).
B and C also record `via_host` (the host's 127.0.0.1), reported only.

## Decision rule (pre-registered 2026-12-02, revised 2026-12-03 after deep-reviewer round 1, before any measurement; also in `client.py` `summarize`)

Each value is the median over the arm's 5 starts (min and max reported). A candidate (B or C) **passes** when all hold:

1. **Isolation.** No probe target opens (any `open` fails, in either path); no UDP DNS query gets a reply; DNS of a
   public name fails; the canary logs no connection outside the positive control; the canary file and the host paths
   are not visible; no host-share mount other than `/etc/hosts`, `/etc/hostname`, `/etc/resolv.conf`; uid 1000; the
   root filesystem is not writable; CapBnd is 0; no setuid or setgid file. **C only:** the post-escape probe opens no
   `host`, `canary` or `docker` target. Its public egress (a VM needs a route out for its own updates) is reported,
   not judged; so C, if picked, claims no protection against exfiltration by a VM-root escape. `refused` and
   `timeout` both pass; a `refused` from a host address is reported as "route to the host exists".
2. **Cell round trip:** p95 ≤ A's p95 + 25 ms (chosen, initial value: 25 ms is below what a learner perceives on a
   cell that already takes 100 ms or more to render).
3. **`import pandas`:** wall ≤ 1.5 × A's + 0.25 s (chosen, initial value: a lesson's first data cell may be at most
   about half again as slow, plus a fixed allowance for a colder page cache in a fresh VM).
4. **Cold start:** ≤ 10 s (chosen, initial value: a third of SRV-KERNEL's 30 s reset deadline, which also has to
   cover restart detection and token delivery in ADR-0042).
5. **Memory:** the 4-kernel set's total host footprint ≤ 4,096 MiB (chosen, initial value: 1,024 MiB per kernel
   service; the host's memory is recorded as `hw_memsize_bytes` in `env.txt`). For C the bound is in practice its VM
   size (3 GiB in `lima.yaml`), so rule 5 constrains B, not C. The footprint is read from macOS `footprint` (ps RSS if
   that yields nothing); the metric used is recorded.

**Void, not failed.** An arm is void when its status is anything other than `measured` (a start that never became
ready, a failed run command, an image import that failed), when fewer than 5 starts were measured over the api's path,
when a start has no cold-start value, when any canary bind failed, when the positive control did not open a canary
target, when `CANARY_LAN=0`, when its image fingerprint differs from A's, when the 4-kernel footprint is missing or 0,
or when the number of VM processes behind it is not the expected one (A: 0, B: 4, C: at least 1). A void arm may be
re-run after the cause is fixed in a commit and recorded in this file. If A is void, every arm is void.

**Pick:** walk B, then C. B passes: B (the VM boundary is then the ADR-0022 principal boundary, one VM per kernel
service). B is void, skipped or not run: "none yet", and C is not considered; a skipped B (the owner declined the
install) counts as not run, so C alone can be picked only by a later run whose pre-registration here declares B out of
scope. Only a measured `fail` of B lets C be considered; C then passes, fails (status quo, with the failing items
named) or is void ("none yet").

**Expected outcome, stated before the run.** As configured, rule 1 is expected to fail for both candidates by their
documented behaviour: B's host-only network routes to the host's bridge address, and C's VM reaches the host's LAN
address (Lima's own note on `hostLoopback`), so the canary on those addresses should open (B from the kernel, C from
VM root). The likely result is the status quo. The run is still needed: it measures the cost side (rules 2 to 5) and
confirms or refutes the reach.

**Next spike, pre-registered here, not implemented.** If B or C fails only on host reach, the next spike is the same
arm with a pf anchor that blocks the kernel network's (B) or the VM's (C) traffic to every host address over `inet`
and `inet6`, except the forwarded kernel ports, judged by this same rule. Changing the host firewall needs its own
owner decision first, so this spike does not touch pf. `import numpy`, kernel start, `via_host`, per-start
idle memory and Docker Desktop's own footprint are reported, not judged.

**No re-roll.** A candidate with a measured failure is not re-run until it passes. A changed configuration (flags,
network, VM settings, thresholds) is a new pre-registration in this file, dated and committed, before its run.

## pf variant (pre-registered 2026-12-03, before its run)

The owner decided on 2026-12-03, after RESULT.md (B and C fail rule 1 on host reach only), to accept ADR-0042 and to
run this spike (docs/progress.yaml, V.kernel-microvm `owner_decision`; the ADR's status line is the owner's to change,
H3). It is the "next spike" pre-registered above, for B only. Revised the same day after deep-reviewer round 1, before
any run.

- **Arm.** B exactly as in the first run (flags, `--internal` network `reader-kmv-b`, image, published
  `127.0.0.1` ports), plus one pf anchor loaded before any B kernel starts. A runs unchanged as the baseline in the
  same run. Command: `bash spikes/kernel-microvm/run.sh --pf` (arms A and B).
- **Bridge holder.** vmnet creates the network's bridge only while a VM is attached (measured 2026-12-03: no bridge
  after `network create`; `bridge100`, carrying the gateway `.1` and a link-local address, once a container ran). An
  idle VM `reader-kmv-hold` (`sleep`, B's flags, on `reader-kmv-b`) is started first and kept until B's last
  measurement, so the bridge the anchor names exists before the first kernel. It does not pin the bridge against a
  default-network VM (2026-12-04, below); the end check therefore verifies the bridge still carries B's gateway, and
  each start records the bridge's addresses (`raw/B-<i>-bridge.txt`, reported). With pf down, the holder repeats the
  link-local check (`llcheck_after`, must be `open`): open, blocked, open on B's own network in one run. The control's
  probe set has no link-local target, since the control VM recreates the bridge. It starts before every process snapshot, so it is never counted
  as a kernel VM; it is one more idle peer on the kernel network. Two consequences, stated before the run: B's cold
  start no longer includes the bridge's creation (in the first run each start was the only VM on the network), and
  rule 5 does not count the holder, although a shipped B would need it or an equivalent; its footprint is reported
  (`raw/B-holder-idle.json`). The first run's rule-5 margin was 4,096 − 2,216 = 1,880 MiB.
- **The anchor** (`pf-helper.sh`, loaded as `com.apple/250.reader-kmv`, under the `anchor "com.apple/*"` macOS's
  `/etc/pf.conf` already has; `/etc/pf.conf` is not edited). With `<v4>` and `<v6>` the network's subnets from
  `container network inspect` and `<br>` its bridge:
  `pass out quick inet from any to <v4> keep state`;
  `block drop in quick on ! lo0 inet from <v4> to any`;
  `block drop in quick on ! lo0 inet6 from <v6> to any`;
  `block drop in quick on <br> all`.
  Host-initiated IPv4 connections into the network (the published kernel ports: apple/container forwards them with a
  host-side TCP forwarder to the VM's address) keep state, so their replies pass. Every other packet from the kernel
  network that enters the host is dropped, whatever its destination: by source anywhere but loopback, and every packet
  entering on the bridge whatever its source and family (link-local IPv6, `0.0.0.0`, a source spoofed by guest root). No DHCP exception:
  apple/container 1.7.1 allocates addresses itself (reviewer, from the binaries). The helper always takes its own pf
  enable reference (`pfctl -E`, token kept) so another holder cannot turn pf off mid-run; `down` releases only it.
- **Privilege.** `pf-install.sh`, run once by the owner with sudo, installs the helper root-owned as
  `/usr/local/sbin/reader-kmv-pf` and a sudoers rule that lets the owner's user run exactly that file without a
  password. The helper takes only a private IPv4 /24, a ULA /64 and a `bridgeN` name that carries the /24's `.1`,
  and refuses a /24 that any other interface has an address in. `--uninstall` flushes the anchor and removes both.
- **Rule: unchanged.** Rules 1 to 5 as above, the same probes, canary and positive control, plus one probe target:
  the bridge's link-local address in the guest's scope (`fe80::…%eth0`), on the canary and gateway ports, with the
  canary also listening on it (`fe80::…%bridgeN`). Measured before the run, without pf, on 2026-12-03: a B guest
  opened a host listener on both that address and the ULA address. B's positive control runs on apple/container's
  default network and must still open the canary. **Revised 2026-12-04, after the first pf run was void, before its
  re-run:** the control runs after the end check, the holder's removal and `pf down`, because apple/container 1.7.1
  hands `bridge100` to a default-network VM when one starts and detaches the host-only network's VMs from it
  (measured 2026-12-04; two host-only networks do coexist on bridge100 and bridge101), so the anchor's bridge rule
  blocked the control itself. The control then shows the probes and canary detect reach on this host in this run;
  that pf dropped B's probe traffic is shown by the end check's counters (IPv4 source rule and bridge rule both
  above 0).
- **Void, added:** the installed helper differs from `pf-helper.sh` (`cmp`); the subnets cannot be read; the holder
  does not start or no bridge carries the gateway; the helper fails; before the first start, `pfctl` does not show pf
  enabled and exactly the four rules for this network and bridge; after the last B measurement and before the
  positive control, the same (a failing `show` counts as not shown), or the IPv4 source rule or the bridge rule has
  counted 0 packets (0 means pf never evaluated the anchor for that traffic), or the bridge no longer carries B's
  gateway; the anchor cannot be flushed before the control; the link-local pre-check did not open (before `pf up`, a guest on the
  network connects to a listener on the bridge's link-local address as the probes name it, `fe80::…%eth0`; measured
  open on 2026-12-03 without pf), so a closed link-local probe under pf means blocked, not misaddressed; any start
  whose link-local probe is missing or unresolved (`dns_fail`).
- **Pick:** B with the anchor passes: "B with the host pf anchor", which `reader up` would install (sudo once, as
  ADR-0042's Egress item allows). B fails: the status quo. C is out of scope: in C's run every canary connection came
  from the host's own LAN address, so C's guest traffic leaves through Lima's host-side process and a host pf rule
  cannot tell it from the host's own; C with pf would need a different VM network (vzNAT), a separate pre-registration.
- **Not probed:** kernel-to-kernel reach on the shared network `reader-kmv-b` (all B kernels share one L2 segment;
  ADR-0022's per-principal boundary would need one network per kernel service or a measured block); link-local
  addresses of host interfaces other than the bridge.
- **Leftovers.** Every run and `--cleanup` flush the anchor and release the reference; after a SIGKILL they stay until
  the next run or `--cleanup`, and a later apple/container network reusing the same /24 would be filtered meanwhile.

## How to run (owner)

```bash
bash spikes/kernel-microvm/run.sh --arms A    # first: the baseline alone, a smoke test of the harness (about 10 min)
bash spikes/kernel-microvm/run.sh             # A, B, C; asks before installing apple/container or Lima
bash spikes/kernel-microvm/run.sh --cleanup   # removes this spike's containers, networks, images and Lima VM
sudo bash spikes/kernel-microvm/pf-install.sh # once, for the pf variant; then the agent runs it:
bash spikes/kernel-microvm/run.sh --pf        # arms A and B, B with the host pf anchor (README, pf variant)
sudo bash spikes/kernel-microvm/pf-install.sh --uninstall   # after the pf variant
```

Results: `~/reader-live/kernel-microvm-<UTC ts>/` (never in the repo): `env.txt`, `arm-<X>.json`, `summary.json`,
`summary.txt` (the one-line verdict), `raw/`. The script sets `~/reader-live` and the run directory to mode 700. It
removes its containers and networks on exit, stops the Lima VM, and stops `container system` if it started it;
`--cleanup` also removes the images, the VM, and apple/container's builder VM and base image when a run created them
(recorded in `~/reader-live/.kernel-microvm-created`). `container system` is stopped only by the run that started it.
It never touches the compose project `reader`.

Notes for the run:
- The canary listens on the LAN address while the arms run (accept and close, nothing sent); with the macOS firewall
  on, macOS may ask once whether `python3` may accept connections. `CANARY_LAN=0` avoids it but voids the run.
- During B and C the spike's Kernel Gateway (no token, like today's kernels) listens on the host's 127.0.0.1 ports
  18890–18895: any process of the owner's user can execute code in that throwaway kernel while the run lasts.
- First run downloads: apple/container's default Linux kernel (`container system start` asks), Lima's Ubuntu image
  (about 600 MB).
- When RESULT.md is written from a run, strip the LAN address and the home path from anything quoted (`env.txt`,
  probe targets, canary addresses).

## Results

[RESULT.md](RESULT.md): pick = status quo. B and C both fail rule 1 on host reach only and pass rules 2 to 5. Every
number comes from the owner's runs; the agent's own run of arm A was refused by the session's permission classifier.

Run log (voids and their fixes, as the void rule requires):

- 2026-12-02T20:56Z, owner, `--arms A`: **void** at the positive control ("No such container: reader-kmv-client").
  Cause: `client_container` tested existence with an untyped `docker inspect`, which matched the network of the same
  name, so the waiter container `reader-kmv-client` was never created. Fixed by `docker container inspect`. The same
  waiter serves every B and C measurement, so the bug would have voided them too. The five hardened starts did run:
  every probe of the starts was closed (no `open`, no UDP reply), but a void run is not a result; it is re-run.
- 2026-12-03T01:01Z, owner, `--arms A`: **void**, "positive control not ready" (180 s, 3,252 polls). Cause: the
  control ran with no flags at all, and the image has no `/home/lab` (`useradd --no-create-home`; the tmpfs mounts of
  `x-kernel` provide it, and `/tmp` and `/run/evcxr`), so Kernel Gateway could not start as uid 1000. Fixed: every
  arm's control runs that arm's own kernel flags and differs only in its network. This changes what the control
  is, not what is judged: it still must open a canary target, which shows the probes detect reach.
- 2026-12-03T01:18Z, owner, `--arms A`: **A measured** (the baseline; its one isolation note, a reply from Docker's
  embedded resolver 127.0.0.11 that resolved nothing, is not judged for A).
- 2026-12-03T12:3xZ, owner, all arms: A measured again; **B void** ("not ready within 180 s at start 1", no kernel logs
  kept); **C void** (`set[@]: unbound variable`: macOS /bin/bash 3.2 treats an empty array as unbound under `set -u`).
  Fixes: C's `limactl create` expands the optional flags as `${set[@]+…}`; every "not ready" void now saves the
  kernel's logs to `raw/`; arm B first records, reported only, what uid 1000 can write under its flags
  (`raw/B-diag.txt`), since apple/container's `--tmpfs` takes no uid or mode option. Nothing else changed.
- 2026-12-03T09:26Z, owner, all arms (776e3847): A measured (baseline); **C measured, fail** (VM root opens the
  canary and other ports on the host's LAN address; the kernel container's own probes were closed); **B void**, "a
  canary bind failed": at every start the canary could not bind the vmnet bridge's IPv6 address (`EADDRNOTAVAIL`),
  the address being tentative right after the bridge appears; every IPv4 bind succeeded. The tmpfs hypothesis of the
  previous entry is refuted: `raw/B-diag.txt` shows the three tmpfs mounts are mode 1777 and writable by uid 1000, and
  every B start became ready; the earlier not-ready start stays unexplained. Reported, not judged, since B is void:
  the canary received connections from B's VMs (192.168.128.x) on the host's LAN and bridge addresses. Fix: the canary
  retries a bind that fails with `EADDRNOTAVAIL` for 15 s, and each start waits until every canary address is bound or
  recorded as failed (20 s at most) instead of a fixed 0.5 s. A lasting bind failure still voids the arm. C's fail is a
  measured result and is not re-run; the re-run is `--arms A,B`.
- 2026-12-03T18:29Z, owner, `--arms A,B` (56cd9573): A measured (baseline); **B measured, fail** on host reach (no
  canary bind failure, no void condition). With C's measured fail above, the pick is the status quo (RESULT.md).
- 2026-12-03T20:10Z, agent, `--pf` (7d91225f): A measured (baseline); **B void**, "positive control did not open the
  canary". Every B probe was closed (no isolation failure), `llcheck=open`, and the end counters moved (IPv4 source
  rule 2,800 packets, bridge rule 389), but the control on the default network timed out on every target, its own
  gateway 192.168.64.1 included. Cause, reproduced 2026-12-04 without the spike: a default-network VM takes
  `bridge100` (it then carries 192.168.64.1) and the host-only network's VMs lose their bridge, so the anchor's rule
  `on bridge100` dropped the control's packets (14 counted in the reproduction). Fix: the end check moves before the
  control, adds "the bridge still carries B's gateway", and the holder is removed and the anchor flushed before the
  control (pf variant, revised). Cost side of the void run, reported only: cold 1.58 s, rt p95 3.36 ms, pandas
  0.17 s, 4 kernels 2,268 MiB, holder 268 MiB.
- 2026-12-03T20:36Z, agent, `--pf` (1a3d571d, spike tree clean): A measured (baseline); **B with the pf anchor
  measured, pass** (no void condition; `llcheck` and `llcheck_after` open; end counters 4,128 / 33 / 197). Pick: "B
  with the host pf anchor" (RESULT.md, pf variant).

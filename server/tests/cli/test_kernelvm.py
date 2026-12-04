"""OPS-CLI's kernel driver under B (`reader.cli.kernelvm`; FR-CLI-26, -27 driver side, -28; INV-CLI-10)
against a simulated host (kernelvm_fakes.HostWorld) with VEC-CLI-5's plan and VEC-CLI-6's output shapes.

@trace FR-CLI-26, FR-CLI-27, FR-CLI-28, INV-CLI-10, VEC-CLI-5, VEC-CLI-6
"""

from __future__ import annotations

import itertools
import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from .conftest import FIXTURES, load_yaml
from .kernelvm_fakes import HELPER, Callers, FakeTime, HostWorld, output

ENV = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": "/Users/x", "LANG": "C.UTF-8"}
PROJECT = "reader-vec"
PLAN = load_yaml(FIXTURES / "kernel-plan-b.yaml")


def kv() -> Any:
    from reader.cli import kernelvm

    return kernelvm


def fill(template: list[str], **slots: Any) -> list[str]:
    out = []
    for item in template:
        for key, value in slots.items():
            item = item.replace(f"<{key}>", str(value))
        out.append(item)
    return out


def make(
    handles: tuple[str, ...] = ("ivan",), *, world: HostWorld | None = None, callers: Callers | None = None,
    clock: FakeTime | None = None, threaded: bool = False, tokens: list[str] | None = None,
) -> tuple[Any, HostWorld, Callers, FakeTime]:
    clock = clock or FakeTime()
    world = world or HostWorld(clock)
    world.clock = clock if not threaded else time.monotonic
    callers = callers or Callers()
    callers.world = world
    extra: dict[str, Any] = {}
    if tokens is not None:
        it = iter(tokens)
        extra["token_factory"] = lambda: next(it)
    if not threaded:
        extra.update(clock=clock, sleep=clock.sleep, submit=lambda fn: fn())
    driver = kv().Driver(
        runner=world, env=ENV, project=PROJECT, kernels=kv().plan(PROJECT, handles, 18800), anchor="stack",
        caller_write=callers.write, caller_running=callers.is_running, **extra,
    )
    return driver, world, callers, clock


def run_for(driver: Any, clock: FakeTime, seconds: float) -> None:
    end = clock.now + seconds
    while clock.now < end:
        driver.step()
        clock.sleep(kv().POLL_INTERVAL_S)


def served(driver: Any) -> set[str]:
    return {k for k, s in driver.states().items() if s.state == "served"}


# VEC-CLI-5: the plan and the constant argv


def test_plan_equals_vec_cli_5() -> None:
    plan = kv().plan(PLAN["input"]["project"], PLAN["input"]["users"], PLAN["input"]["host_port_base"])
    got = [
        {"kernel": s.kernel, "vm": s.vm, "network": s.network, "gateway_port": s.gateway_port,
         "control_port": s.control_port, "caller": s.caller, "caller_uid": s.caller_uid,
         "forwarder": s.forwarder, "compose_network": s.compose_network}
        for s in plan
    ]
    assert got == PLAN["services"]


def test_argv_equal_vec_cli_5() -> None:
    m = kv()
    spec = m.plan(PROJECT, ["ivan"], 18800)[3]
    slots = {"vm": spec.vm, "project": PROJECT, "kernel": spec.kernel, "network": spec.network,
             "gateway_port": spec.gateway_port, "control_port": spec.control_port}
    assert m.run_argv(spec, PROJECT, "reader-kernel:local") == fill(PLAN["run-argv"], **slots)
    assert m.delete_argv(spec.vm) == fill(PLAN["delete-argv"], **slots)
    assert m.network_create_argv(spec, PROJECT) == fill(PLAN["network-create-argv"], **slots)
    assert m.kernel_delivery_argv(spec.vm) == fill(PLAN["kernel-delivery-argv"], **slots)
    assert m.pf_argv("show", "stack") == PLAN["pf-show-argv"]
    assert m.pf_argv("down", "stack") == PLAN["pf-down-argv"]
    assert m.pf_argv("apply", "stack", ["a,b,c"]) == [*PLAN["pf-apply-argv"][:5], "a,b,c"]
    assert m.HELPER == HELPER
    assert m.ANCHORS == {"stack": "com.apple/250.reader-kernels", "test": "com.apple/251.reader-kernels-test"}


def test_bounds_are_the_spec_constants() -> None:
    m = kv()
    assert (m.CONTAINER_VERSION, m.MAX_KERNEL_SERVICES, m.POLL_INTERVAL_S, m.PF_CHECK_INTERVAL_S) == (
        "1.7.1", 8, 0.5, 2)
    assert (m.BRIDGE_WAIT_S, m.START_BACKOFF_S, m.CALL_TIMEOUT_S, m.IMAGE_LOAD_TIMEOUT_S) == (
        10, (1, 2, 4, 8, 16, 30), 10, 300)


def test_more_than_max_kernel_services_is_refused() -> None:
    from reader.cli.errors import CliError

    assert len(kv().plan(PROJECT, [f"u{i}" for i in range(5)], 18800)) == 8
    with pytest.raises(CliError) as caught:
        kv().plan(PROJECT, [f"u{i}" for i in range(6)], 18800)
    assert caught.value.code == "too_many_kernels"
    assert "9" in str(caught.value)


# FR-CLI-26 (a): preconditions; VEC-CLI-6's parsers


def test_preconditions_codes() -> None:
    from reader.cli.errors import CliError

    world = HostWorld()
    kv().check_preconditions(world, ENV)   # 1.7.1, running
    world.version = b"container CLI version 1.8.0 (build: release)\n"
    with pytest.raises(CliError) as caught:
        kv().check_preconditions(world, ENV)
    assert caught.value.code == "container_unsupported"
    world.version = output("version.txt")
    world.status_running = False
    with pytest.raises(CliError) as caught:
        kv().check_preconditions(world, ENV)
    assert caught.value.code == "container_stopped"
    world.fail_always.add("--version")
    with pytest.raises(CliError) as caught:
        kv().check_preconditions(world, ENV)
    assert caught.value.code == "container_unsupported"


def test_parsers_read_vec_cli_6() -> None:
    m = kv()
    vms = {v.name: v for v in m.parse_ls(output("ls.json"))}
    assert vms["reader-vec-kernel-verify"].state == "running"
    assert vms["reader-vec-kernel-verify"].labels["org.reader-ai.kernel"] == "kernel-verify"
    assert vms["reader-vec-kernel-agent"].state == "stopped"
    assert m.default_network_running(list(vms.values())) is True
    assert {v.name for v in vms.values() if v.on_default} == {"scratch", "old-scratch", "buildkit"}
    net = m.parse_network(output("network-inspect.json"))
    assert (net.v4, net.v6, net.gateway) == ("192.0.2.0/24", "fd00:db8:0:1::/64", "192.0.2.1")
    assert net.labels == {"org.reader-ai.project": "reader-vec", "org.reader-ai.kernel": "kernel-verify"}
    assert m.bridges_carrying(output("ifconfig.txt").decode(), "192.0.2.1") == ["bridge101"]
    assert m.bridges_carrying(output("ifconfig.txt").decode(), "198.51.100.1") == ["bridge100"]
    assert m.bridges_carrying(output("ifconfig.txt").decode(), "192.0.2.9") == []


def test_stopped_default_network_vm_blocks_nothing() -> None:
    m = kv()
    vms = [v for v in m.parse_ls(output("ls.json")) if v.name in ("old-scratch", "reader-vec-kernel-verify")]
    assert m.default_network_running(vms) is False
    assert m.default_network_running([]) is False


def test_unparseable_running_vm_counts_as_default_network() -> None:
    item = {"id": "x", "configuration": {"id": "x"}, "status": {"state": "running"}}
    vms = kv().parse_ls(json.dumps([item]))
    assert kv().default_network_running(vms) is True


# FR-CLI-26 (b): networks and leftovers at driver start


def test_prepare_creates_networks_holds_subnets_and_orders_deletes_before_the_empty_apply() -> None:
    world = HostWorld()
    labels = {"org.reader-ai.project": PROJECT, "org.reader-ai.kernel": "kernel-verify"}
    world.add_network("reader-vec-net-kernel-verify", labels)
    world.add_vm("reader-vec-kernel-verify", labels, "reader-vec-net-kernel-verify")        # a leftover
    bob = {"org.reader-ai.project": PROJECT, "org.reader-ai.kernel": "kernel-user-bob"}
    world.add_network("reader-vec-net-kernel-user-bob", bob)
    world.add_vm("reader-vec-kernel-user-bob", bob, "reader-vec-net-kernel-user-bob")         # a removed user
    world.add_vm("reader-vec-kernel-agent", {}, "elsewhere", state="stopped")                 # unlabelled
    driver, world, _callers, _clock = make(world=world)
    driver.prepare()
    kinds = world.kinds()
    deletes = [c.argv[-1] for c in world.by_kind("delete")]
    assert set(deletes) == {"reader-vec-kernel-verify", "reader-vec-kernel-user-bob"}
    assert "reader-vec-kernel-agent" in world.vms              # never deleted: labels do not match
    assert "reader-vec-net-kernel-user-bob" not in world.networks
    assert [c.argv[-1] for c in world.by_kind("network-delete")] == ["reader-vec-net-kernel-user-bob"]
    first_apply = kinds.index("pf-apply")
    assert world.by_kind("pf-apply")[0].argv == kv().pf_argv("apply", "stack", [])
    assert max(i for i, k in enumerate(kinds) if k == "delete") < first_apply
    assert "run" not in kinds
    created = {c.argv[-1] for c in world.by_kind("network-create")}
    assert created == {f"reader-vec-net-{k}" for k in ("kernel-agent", "kernel-pair-1", "kernel-user-ivan")}
    for create in world.by_kind("network-create"):
        assert "--internal" in create.argv
    driver.step()
    assert kinds.index("pf-apply") < world.kinds().index("run")


def test_foreign_network_stops_up() -> None:
    from reader.cli.errors import CliError

    world = HostWorld()
    # the kernel label is missing
    world.add_network("reader-vec-net-kernel-agent", {"org.reader-ai.project": PROJECT})
    driver, *_ = make(world=world)
    with pytest.raises(CliError) as caught:
        driver.prepare()
    assert caught.value.code == "foreign_object"


def test_changed_network_inspect_fails_the_start_with_network_changed() -> None:
    driver, world, _callers, _clock = make()
    driver.prepare()
    world.inspect_override["reader-vec-net-kernel-verify"] = {
        "ipv4Subnet": "192.0.99.0/24", "ipv4Gateway": "192.0.99.1", "ipv6Subnet": "fd00:db8:0:99::/64"}
    driver.step()
    state = driver.states()["kernel-verify"]
    assert (state.state, state.last_error) == ("failed", "network_changed")
    assert "kernel-verify" not in {c.argv[-1] for c in world.by_kind("exec")}


# FR-CLI-26 (d): the start sequence


def test_start_sequence_order_and_served() -> None:
    driver, world, callers, _clock = make()
    driver.prepare()
    start = len(world.calls)
    driver.step()
    assert served(driver) == {"kernel-verify", "kernel-agent", "kernel-pair-1", "kernel-user-ivan"}
    calls = world.calls[start:]
    for spec in kv().plan(PROJECT, ["ivan"], 18800):
        mine = [i for i, c in enumerate(calls) if spec.vm in c.argv or c.argv[-1:] == [spec.kernel]]
        run = next(i for i in mine if calls[i].kind == "run")
        exec_ = next(i for i in mine if calls[i].kind == "exec")
        caller = next(i for i in mine if calls[i].kind == "caller-write")
        bridge = next(i for i in range(run, exec_) if calls[i].kind == "ifconfig")
        apply = next(i for i in range(bridge, exec_) if calls[i].kind == "pf-apply")
        show = next(i for i in range(apply, exec_) if calls[i].kind == "pf-show")
        assert run < bridge < apply < show < exec_ < caller
        gw = world.networks[spec.network]["gw"]
        assert any(e.startswith(gw[:-1] + "0/24,") for e in calls[apply].argv[5:])
    assert all(t is not None and len(t) == 43 for t in world.kernel_tokens().values())
    for spec in kv().plan(PROJECT, ["ivan"], 18800):
        assert callers.files[(spec.caller, spec.kernel)] == world.vms[spec.vm].token
    steps = [s for (_t, k, s) in driver.events() if k == "kernel-verify"]
    assert steps[:6] == ["created", "bridge_found", "pf_applied", "kernel_token", "caller_token", "served"]


def test_missing_bridge_deletes_the_vm_and_backs_off() -> None:
    m = kv()
    driver, world, _callers, clock = make()
    driver.prepare()
    world.no_bridge.add("reader-vec-net-kernel-verify")
    run_for(driver, clock, 60)
    runs = [c.start for c in world.by_kind("run") if "reader-vec-kernel-verify" in c.argv]
    failures = [t for (t, k, s) in driver.events() if k == "kernel-verify" and s == "failed"]
    assert len(runs) >= 4
    for i, backoff in enumerate(m.START_BACKOFF_S[:3]):
        assert runs[i + 1] - runs[i] >= m.BRIDGE_WAIT_S + backoff
        assert runs[i + 1] - failures[i] < backoff + m.POLL_INTERVAL_S + 0.01
    assert driver.states()["kernel-verify"].last_error == "no_bridge"
    assert "reader-vec-kernel-verify" not in world.vms or world.vms["reader-vec-kernel-verify"].token is None
    assert world.kernel_tokens().get("reader-vec-kernel-verify") is None
    assert served(driver) == {"kernel-agent", "kernel-pair-1", "kernel-user-ivan"}


def test_stopped_vm_is_deleted_and_recreated_with_a_new_token() -> None:
    driver, world, callers, clock = make()
    driver.prepare()
    driver.step()
    old = world.vms["reader-vec-kernel-user-ivan"].token
    other = world.vms["reader-vec-kernel-verify"].token
    world.stop_vm("reader-vec-kernel-user-ivan")             # POST /control/exit: PID 1 exits
    clock.sleep(kv().POLL_INTERVAL_S)
    driver.step()
    deletes = [c.argv for c in world.by_kind("delete")]
    assert ["container", "delete", "--force", "reader-vec-kernel-user-ivan"] in deletes
    new = world.vms["reader-vec-kernel-user-ivan"].token
    assert new is not None
    assert new != old
    assert callers.files[("api", "kernel-user-ivan")] == new
    assert world.vms["reader-vec-kernel-verify"].token == other      # another kernel untouched
    assert served(driver) == {"kernel-verify", "kernel-agent", "kernel-pair-1", "kernel-user-ivan"}


def test_starts_overlap_while_helper_calls_never_do() -> None:
    world = HostWorld()
    world.delays = {"run": 0.3, "pf-apply": 0.05, "pf-show": 0.05}
    driver, world, _callers, _ = make(world=world, threaded=True)
    driver.prepare()
    driver.step()
    deadline = time.monotonic() + 15
    while len(served(driver)) < 4 and time.monotonic() < deadline:
        time.sleep(0.05)
        driver.step()
    driver.stop()
    assert len(world.by_kind("run")) >= 4
    runs = sorted(world.by_kind("run"), key=lambda c: c.start)[:4]
    assert runs[1].start < runs[0].end            # two starts ran at the same time
    helper = sorted((c for c in world.calls if c.kind.startswith("pf-")), key=lambda c: c.start)
    for a, b in itertools.pairwise(helper):
        assert a.end <= b.start + 1e-6            # serialised


def test_poll_never_deletes_a_vm_whose_start_is_in_flight() -> None:
    """Every start is held in its bridge wait while the poll runs 30 times: the poll sees each VM running or
    not yet listed, and must neither delete it nor start it a second time."""
    gate = threading.Event()
    driver, world, _callers, _ = make(threaded=True)
    world.delays = {"run": 0.4}      # the VM is not listed yet while its start is in flight
    driver.prepare()
    world.before_call = lambda argv: gate.wait(1.0) if argv == ["ifconfig"] and not gate.is_set() else None
    poller = threading.Thread(target=lambda: [driver.step() or time.sleep(0.02) for _ in range(30)])
    poller.start()
    poller.join()
    gate.set()
    deadline = time.monotonic() + 10
    while len(served(driver)) < 4 and time.monotonic() < deadline:
        time.sleep(0.05)
        driver.step()
    driver.stop()
    first_run = {c.argv[c.argv.index("--name") + 1]: c.start for c in world.by_kind("run")}
    early_deletes = [c for c in world.by_kind("delete") if c.start < max(first_run.values())]
    assert early_deletes == []
    assert len(world.by_kind("run")) == 4          # each kernel started once, never twice at once


# FR-CLI-26 (e): the default network


def test_running_default_network_vm_stops_starts_and_deletes_kernels() -> None:
    driver, world, _callers, clock = make()
    driver.prepare()
    driver.step()
    assert len(served(driver)) == 4
    world.add_default_vm("buildkit", builder=True)
    clock.sleep(kv().POLL_INTERVAL_S)
    driver.step()
    assert not any(n.startswith("reader-vec-kernel-") for n in world.vms)
    assert {s.last_error for s in driver.states().values()} == {"default_network_vm"}
    runs = len(world.by_kind("run"))
    run_for(driver, clock, 5)
    assert len(world.by_kind("run")) == runs            # nothing starts while it runs
    world.others.clear()
    run_for(driver, clock, 2)
    assert len(served(driver)) == 4


def test_stopped_default_network_vm_does_not_block_starts() -> None:
    world = HostWorld()
    world.add_default_vm("old-scratch", state="stopped")
    driver, world, _callers, _clock = make(world=world)
    driver.prepare()
    driver.step()
    assert len(served(driver)) == 4


# FR-CLI-26 (f): the image, never `container build`


@pytest.mark.parametrize("layout", ["oci", "docker"])
def test_image_load(tmp_path: Path, layout: str) -> None:
    from reader.cli.errors import CliError

    world = HostWorld()
    world.save_layout = layout
    if layout == "oci":
        kv().ensure_image(world, ENV, tmp_path)
        assert world.by_kind("image-load")[0].argv[:4] == ["container", "image", "load", "--input"]
        assert (tmp_path / "kernel-image-id").read_text().strip() == "sha256:abc"
        assert not (tmp_path / "kernel-image.tar").exists()
        before = len(world.calls)
        kv().ensure_image(world, ENV, tmp_path)           # same id, image present: no reload
        assert "image-load" not in [c.kind for c in world.calls[before:]]
    else:
        with pytest.raises(CliError) as caught:
            kv().ensure_image(world, ENV, tmp_path)
        assert caught.value.code == "kernel_image_format"
        assert world.by_kind("image-load") == []
        assert not (tmp_path / "kernel-image.tar").exists()
    assert not any(c.argv[:2] == ["container", "build"] for c in world.calls)


# FR-CLI-26 (h): SIGTERM


def test_stop_deletes_every_project_kernel_vm_then_applies_zero_entries() -> None:
    driver, world, _callers, _clock = make()
    driver.prepare()
    driver.step()
    world.add_vm("reader-vec-kernel-agent-copy", {}, "x")
    before = len(world.calls)
    driver.stop()
    tail = world.calls[before:]
    kinds = [c.kind for c in tail]
    deleted = {c.argv[-1] for c in tail if c.kind == "delete"}
    assert deleted == {s.vm for s in kv().plan(PROJECT, ["ivan"], 18800)}
    assert kinds.index("pf-apply") > max(i for i, k in enumerate(kinds) if k == "delete")
    assert tail[kinds.index("pf-apply")].argv == kv().pf_argv("apply", "stack", [])
    assert "run" not in kinds
    assert "reader-vec-kernel-agent-copy" in world.vms
    assert {s.state for s in driver.states().values()} == {"stopped"}


# FR-CLI-27 (c) and (e): entries, the expected set and the running pf check


def _entries(world: HostWorld) -> list[list[str]]:
    return [c.argv[5:] for c in world.by_kind("pf-apply") if c.code == 0]


def _entry_of(world: HostWorld, network: str, bridge: str | None = None) -> str:
    net = world.networks[network]
    return f"{net['v4']},{net['v6']},{bridge or world.bridge_of[network]}"


def test_each_apply_lists_the_running_kernels_with_a_found_bridge() -> None:
    driver, world, _callers, clock = make()
    driver.prepare()
    driver.step()
    last = _entries(world)[-1]
    assert sorted(last) == sorted(_entry_of(world, s.network) for s in kv().plan(PROJECT, ["ivan"], 18800))
    assert driver.expected == last
    agent = _entry_of(world, "reader-vec-net-kernel-agent")
    world.stop_vm("reader-vec-kernel-agent")
    clock.sleep(kv().POLL_INTERVAL_S)
    world.fail_always.add("run")         # keep it down to see the apply without it
    driver.step()
    without = [e for e in _entries(world) if agent not in e]
    assert without
    assert len(without[-1]) == 3


def test_failed_start_drops_its_entry() -> None:
    world = HostWorld()
    driver, world, _callers, _clock = make(world=world)
    driver.prepare()
    world.fail["exec"] = 4                 # the first kernel's token write fails (1 + 3 retries)
    driver.step()
    assert driver.states()["kernel-verify"].state == "failed"
    applies = _entries(world)
    v4 = world.networks["reader-vec-net-kernel-verify"]["v4"]
    verify_entries = [e for e in applies if any(x.startswith(v4) for x in e)]
    assert verify_entries
    assert verify_entries[-1] is not applies[-1]
    assert not any(x.startswith(v4) for x in applies[-1])


def test_validation_failure_from_a_vm_that_stopped_meanwhile_retries_once_and_fails_nothing() -> None:
    driver, world, _callers, clock = make()
    driver.prepare()
    driver.step()
    world.stop_vm("reader-vec-kernel-agent")             # stops after the listing the next apply is based on
    stopped_once = {"done": False}

    def stop_between(argv: list[str]) -> None:
        if argv[:3] == ["sudo", "-n", HELPER] and argv[3] == "apply" and not stopped_once["done"]:
            stopped_once["done"] = True
            world.stop_vm("reader-vec-kernel-pair-1")

    world.before_call = stop_between
    clock.sleep(kv().POLL_INTERVAL_S)
    driver.step()
    failed = {k for k, s in driver.states().items() if s.state == "failed"}
    assert failed == set()
    assert world.vms["reader-vec-kernel-verify"].token is not None
    assert "kernel-verify" in served(driver)
    assert "kernel-user-ivan" in served(driver)


def test_failed_apply_with_a_running_vm_fails_only_the_triggering_start() -> None:
    driver, world, _callers, clock = make()
    driver.prepare()
    driver.step()
    world.stop_vm("reader-vec-kernel-agent")
    clock.sleep(kv().POLL_INTERVAL_S)
    world.fail["pf-apply"] = 2
    expected_before = list(driver.expected)
    driver.step()
    states = driver.states()
    assert served(driver) >= {"kernel-verify", "kernel-pair-1", "kernel-user-ivan"}
    assert states["kernel-agent"].state in ("failed", "starting", "served")
    assert driver.expected != []
    assert driver.expected == expected_before or len(driver.expected) >= 3


@pytest.mark.parametrize("break_it", ["disable", "no-main-anchor", "flush", "bridge-gone"])
def test_failing_pf_check_deletes_every_kernel(break_it: str) -> None:
    driver, world, _callers, clock = make()
    driver.prepare()
    driver.step()
    if break_it == "disable":
        world.pf_enabled = False
    elif break_it == "no-main-anchor":
        world.main_anchor = False
    elif break_it == "flush":
        world.anchor_rules["stack"] = []
    else:
        world.bridge_of.pop("reader-vec-net-kernel-pair-1")
    world.fail_always.add("run")         # hold the restarts back to observe the deletes
    run_for(driver, clock, kv().PF_CHECK_INTERVAL_S + 1)
    assert not any(n.startswith("reader-vec-kernel-") for n in world.vms)
    assert served(driver) == set()
    assert any(s == "pf_check_failed" for (_t, _k, s) in driver.events())
    world.fail_always.discard("run")
    world.pf_enabled, world.main_anchor = True, True
    run_for(driver, clock, 40)
    assert len(served(driver)) == 4      # restarted through the start sequence and the backoff


def test_show_failures_from_vec_cli_6() -> None:
    m = kv()
    entry = "192.0.2.0/24,fd00:db8:0:1::/64,bridge101"
    assert m.show_ok(output("show-enabled.txt").decode(), [entry]) is True
    for name in ("show-disabled.txt", "show-no-main-anchor.txt", "show-rules-differ.txt"):
        assert m.show_ok(output(name).decode(), [entry]) is False
    assert m.show_ok(output("show-rules-differ.txt").decode(), []) is True
    assert m.show_ok(output("show-enabled.txt").decode(), []) is False


def test_stopped_vms_missing_bridge_deletes_nothing() -> None:
    driver, world, _callers, clock = make()
    driver.prepare()
    driver.step()
    world.fail_always.add("run")
    world.stop_vm("reader-vec-kernel-agent")             # its bridge goes with it
    run_for(driver, clock, kv().PF_CHECK_INTERVAL_S + 1)
    kept = {"reader-vec-kernel-verify", "reader-vec-kernel-pair-1", "reader-vec-kernel-user-ivan"}
    assert kept <= set(world.vms)
    assert served(driver) == {"kernel-verify", "kernel-pair-1", "kernel-user-ivan"}
    assert not any(s == "pf_check_failed" for (_t, _k, s) in driver.events())


def test_pf_check_can_be_paused() -> None:
    driver, world, _callers, clock = make()
    driver.prepare()
    driver.step()
    driver.pf_check_enabled = False
    world.anchor_rules["stack"] = []
    run_for(driver, clock, 5)
    assert len(served(driver)) == 4


# FR-CLI-28: tokens


def test_new_token_is_43_urlsafe_characters_never_repeated() -> None:
    tokens = [kv().new_token() for _ in range(1000)]
    assert len(set(tokens)) == 1000
    assert all(len(t) == 43 and t.replace("-", "a").replace("_", "a").isalnum() for t in tokens)


def test_kernel_write_precedes_caller_write_and_argv_carries_no_token() -> None:
    driver, world, _callers, _clock = make()
    driver.prepare()
    driver.step()
    for c in world.by_kind("exec"):
        assert c.argv == kv().kernel_delivery_argv(c.argv[5])
        assert c.stdin is not None
        assert c.stdin.decode() not in " ".join(c.argv)
    kinds = world.kinds()
    assert kinds.index("exec") < kinds.index("caller-write")


def test_caller_not_running_gets_no_write_and_no_log(caplog: pytest.LogCaptureFixture) -> None:
    import logging

    caplog.set_level(logging.DEBUG)
    callers = Callers(running={"worker"})
    driver, world, callers, clock = make(callers=callers)
    driver.prepare()
    driver.step()
    assert [w for w in callers.writes if w[0] == "api"] == []
    assert driver.states()["kernel-user-ivan"].state == "starting"
    assert "kernel-user-ivan" not in caplog.text
    run_for(driver, clock, 3)
    assert [w for w in callers.writes if w[0] == "api"] == []
    tokens = dict(driver.current_tokens("api"))
    assert tokens["kernel-user-ivan"] == world.vms["reader-vec-kernel-user-ivan"].token
    assert set(tokens) == {"kernel-pair-1", "kernel-user-ivan"}
    callers.running.add("api")
    driver.caller_started("api")
    assert driver.states()["kernel-user-ivan"].state == "served"


def test_failed_caller_write_retries_on_the_next_poll() -> None:
    callers = Callers()
    callers.fail_next = 1
    driver, _world, callers, clock = make(callers=callers)
    driver.prepare()
    driver.step()
    assert driver.states()["kernel-verify"].state == "starting"
    clock.sleep(kv().POLL_INTERVAL_S)
    driver.step()
    assert driver.states()["kernel-verify"].state == "served"
    assert callers.writes.count(("worker", "kernel-verify")) == 2


def test_caller_start_before_the_kernel_write_delivers_no_token() -> None:
    driver, world, _callers, _clock = make()
    driver.prepare()
    seen: list[list[tuple[str, str]]] = []

    def at_run(argv: list[str]) -> None:
        if argv[:2] == ["container", "run"] and "reader-vec-kernel-user-ivan" in argv:
            seen.append(list(driver.current_tokens("api")))

    world.before_call = at_run
    driver.step()
    assert seen == [[("kernel-pair-1", world.vms["reader-vec-kernel-pair-1"].token)]] or seen == [[]]
    assert all(k != "kernel-user-ivan" for k, _ in seen[0])


def test_on_change_never_sees_a_token(tmp_path: Path) -> None:
    snapshots: list[str] = []
    tokens = [f"CANARY{i:037d}" for i in range(100)]
    driver, world, _callers, clock = make(tokens=tokens)
    driver.on_change = lambda states: snapshots.append(json.dumps(states))
    driver.prepare()
    driver.step()
    world.stop_vm("reader-vec-kernel-verify")
    clock.sleep(kv().POLL_INTERVAL_S)
    driver.step()
    assert snapshots
    assert all("CANARY" not in s for s in snapshots)
    rows = json.loads(snapshots[-1])
    kernels = {"kernel-verify", "kernel-agent", "kernel-pair-1", "kernel-user-ivan"}
    assert {r["kernel"] for r in rows} == kernels
    assert set(rows[0]) == {"kernel", "vm", "state", "network", "bridge", "since", "last_error"}


# INV-CLI-10: fail closed under failure injection and interleavings

KINDS = ["network-inspect", "run", "ifconfig", "pf-apply", "pf-show", "exec", "ls", "delete"]
OPS = st.one_of(
    st.tuples(st.just("step")),
    st.tuples(st.just("fail"), st.sampled_from(KINDS), st.integers(1, 3)),
    st.tuples(st.just("stop"), st.integers(0, 7)),
    st.tuples(st.just("stop_at_helper"), st.integers(0, 7)),
    st.tuples(st.just("pf"), st.sampled_from(["disable", "flush", "main"])),
    st.tuples(st.just("default"), st.booleans()),
    st.tuples(st.just("caller"), st.sampled_from(["api", "worker"]), st.booleans()),
    st.tuples(st.just("advance"), st.sampled_from([0.5, 2.0, 10.0])),
    st.tuples(st.just("pattern"), st.sampled_from(["ls", "pf-apply", "pf-show", "ifconfig"]),
              st.lists(st.booleans(), min_size=1, max_size=6)),
)


def _apply_ops(ops: list[tuple[Any, ...]], handles: tuple[str, ...]) -> tuple[Any, HostWorld]:
    driver, world, callers, clock = make(handles)
    specs = kv().plan(PROJECT, handles, 18800)
    driver.prepare()
    pending_stop: list[str] = []

    def hook(argv: list[str]) -> None:
        if pending_stop and argv[:3] == ["sudo", "-n", HELPER]:
            world.stop_vm(pending_stop.pop())

    world.before_call = hook
    for op in ops:
        if op[0] == "step":
            driver.step()
        elif op[0] == "fail":
            world.fail[op[1]] = world.fail.get(op[1], 0) + op[2]
        elif op[0] == "pattern":   # e.g. `ls` succeeds, then fails inside the same step
            world.fail_pattern[op[1]] = list(op[2])
        elif op[0] == "stop":
            world.stop_vm(specs[op[1] % len(specs)].vm)
        elif op[0] == "stop_at_helper":
            pending_stop.append(specs[op[1] % len(specs)].vm)
        elif op[0] == "pf":
            if op[1] == "disable":
                world.pf_enabled = False
            elif op[1] == "flush":
                world.anchor_rules["stack"] = []
            else:
                world.main_anchor = not world.main_anchor
        elif op[0] == "default":
            world.others = []
            if op[1]:
                world.add_default_vm("buildkit", builder=True)
        elif op[0] == "caller":
            (callers.running.add if op[2] else callers.running.discard)(op[1])
        else:
            clock.sleep(op[1])
            driver.step()
    return driver, world


def _check_inv_cli_10(driver: Any, world: HostWorld) -> None:
    calls = world.calls
    show_ok = kv().show_ok
    for i, c in enumerate(calls):
        if c.kind == "run":    # (4)
            ports = [c.argv[j + 1] for j, a in enumerate(c.argv) if a == "-p"]
            assert ports
            assert all(p.startswith("127.0.0.1:") for p in ports)
            assert c.argv[-2:] == ["--token-file", "/run/reader/token"]
        if c.kind == "exec" and c.code == 0:    # (1)
            vm = c.argv[5]
            run = max(j for j in range(i) if calls[j].kind == "run" and vm in calls[j].argv)
            between = calls[run:i]
            assert not any(x.kind == "ls" and x.default_running for x in between)
            network = calls[run].argv[calls[run].argv.index("--network") + 1]
            v4 = world.networks[network]["v4"] if network in world.networks else None
            applies = [j for j in range(run, i) if calls[j].kind == "pf-apply" and calls[j].code == 0
                       and any(e.startswith(f"{v4},") for e in calls[j].argv[5:])]
            assert applies, "token written without a successful apply of its entry"
            last = applies[-1]
            shows = [x for x in calls[last:i] if x.kind == "pf-show"]
            assert shows
            assert show_ok(shows[-1].out.decode(), calls[last].argv[5:])
        if c.kind == "pf-apply":    # (2)
            entries = c.argv[5:]
            for name, (state, token) in c.snapshot.items():
                if state == "running" and token and name.startswith(f"{PROJECT}-kernel-"):
                    vm_network = world.vms[name].network if name in world.vms else None
                    if vm_network is None or vm_network not in world.networks:
                        continue
                    v4 = world.networks[vm_network]["v4"]
                    assert any(e.startswith(f"{v4},") for e in entries), f"{name} missing from an apply"
    events = driver.events()    # (3)
    for idx, (_t, _kernel, step) in enumerate(events):
        if step in ("pf_check_failed", "default_network_vm"):
            later = events[idx + 1:]
            for k in {k for (_t2, k, _s) in later}:
                mine = [s for (_t2, k2, s) in later if k2 == k]
                if "served" in mine:
                    first = mine.index("served")
                    assert "deleted" in mine[:first] or "created" in mine[:first], (k, mine)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(ops=st.lists(OPS, max_size=40), users=st.integers(1, 5))
def test_inv_cli_10_fail_closed(ops: list[tuple[Any, ...]], users: int) -> None:
    handles = tuple(f"u{i}" for i in range(users))
    driver, world = _apply_ops([("step",), *ops, ("advance", 2.0), ("advance", 2.0)], handles)
    _check_inv_cli_10(driver, world)


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(ops=st.lists(st.one_of(st.tuples(st.just("stop_at_helper"), st.integers(0, 7)),
                              st.tuples(st.just("stop"), st.integers(0, 7)),
                              st.tuples(st.just("advance"), st.sampled_from([0.5, 2.0]))), max_size=30))
def test_a_vm_stopping_between_listing_and_helper_call_never_deletes_another_kernel(
    ops: list[tuple[Any, ...]],
) -> None:
    """INV-CLI-10 (5): without pf or default-network faults, no running, served kernel VM is ever deleted."""
    _driver, world = _apply_ops([("step",), *ops], ("ivan", "anna"))
    for c in world.by_kind("delete"):
        state = c.snapshot.get(c.argv[-1])
        running_served = state is not None and state[0] == "running" and state[1]
        assert not running_served, f"deleted a running kernel {c.argv[-1]}"


def test_an_unknown_listing_never_empties_the_anchor_under_running_kernels() -> None:
    """Code review round 1 B1: a failing restart whose listings fail must not apply an anchor without the
    entries of the kernels still running with tokens, and the pf check must notice a dropped entry."""
    driver, world, _callers, clock = make()
    driver.prepare()
    run_for(driver, clock, 3)
    assert len(served(driver)) == 4
    world.fail_always.add("run")
    world.stop_vm(f"{PROJECT}-kernel-verify")

    def after_run(argv: list[str]) -> None:
        if argv[:2] == ["container", "run"]:
            world.fail_pattern["ls"] = [True, True]   # the failure path's listings

    world.before_call = after_run
    run_for(driver, clock, 60)
    for c in world.by_kind("pf-apply"):
        if c.code != 0:
            continue
        for name, (state, token) in c.snapshot.items():
            if state == "running" and token:
                v4 = world.networks[world.vms[name].network]["v4"] if name in world.vms else None
                assert v4 is None or any(e.startswith(f"{v4},") for e in c.argv[5:]), name
    assert served(driver) == {"kernel-agent", "kernel-pair-1", "kernel-user-ivan"}
    driver.expected = []                            # an entry dropped by any path: the pf check fails closed
    run_for(driver, clock, kv().PF_CHECK_INTERVAL_S + 1)
    assert any(s == "pf_check_failed" for (_t, _k, s) in driver.events())


def test_a_reset_during_another_reset_never_deletes_the_just_served_kernel() -> None:
    """Code review round 1 B2 (FR-CLI-26 g): kernel-verify stops while kernel-agent's restart is in flight;
    the poll must not judge kernel-agent against a listing older than its finished restart."""
    driver, world, _callers, _ = make(threaded=True)
    driver.pf_check_enabled = False
    driver.start()
    deadline = time.monotonic() + 10
    while len(served(driver)) < 4 and time.monotonic() < deadline:
        time.sleep(0.05)
    assert len(served(driver)) == 4
    verify, agent = f"{PROJECT}-kernel-verify", f"{PROJECT}-kernel-agent"
    world.delays.update({"delete": 0.6, "run": 0.7})
    armed = {"on": True}

    def hook(argv: list[str]) -> None:
        if armed["on"] and argv[:2] == ["container", "run"] and agent in argv:
            armed["on"] = False
            world.stop_vm(verify)

    world.before_call = hook
    start = len(world.calls)
    world.stop_vm(agent)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and (armed["on"] or len(served(driver)) < 4):
        time.sleep(0.1)
    time.sleep(1.5)
    before_stop = len(world.calls)
    driver.stop()
    deletes = [c for c in world.calls[start:before_stop] if c.kind == "delete"]
    hits = [c.argv[-1] for c in deletes if c.snapshot.get(c.argv[-1]) == ("running", True)]
    assert hits == []
    agent_steps = [s for (_t, k, s) in driver.events() if k == "kernel-agent"]
    assert "vm_exists" not in str(driver.states()["kernel-agent"].last_error)
    assert agent_steps.count("served") == 2

"""`reader` under `kernels.runtime: apple-container` (ADR-0042 option B): the override, profiles and runtime
switch, the delivery plan with kernel tokens, up/down/status/doctor, and the token leak scans. Under `docker`
none of the B calls runs (the existing tests keep their oracles).

@trace FR-CLI-4, FR-CLI-5, FR-CLI-6, FR-CLI-7, FR-CLI-8, FR-CLI-10, FR-CLI-13, FR-CLI-15
@trace INV-CLI-1, INV-CLI-2, VEC-CLI-2, VEC-CLI-3, FR-CLI-26, FR-CLI-28
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    COMPOSE,
    DEPLOY_FIXTURES,
    FIXTURES,
    World,
    held_lock,
    load_yaml,
    make_world,
    ps_lines,
    rendered,
    stack,
    write_config,
    writes,
)
from .kernelvm_fakes import output
from .test_stack import _comparable, _swap

B_CONFIG = "kernels: {runtime: apple-container, host_port_base: 18800}\n"
CANARY_TOKEN = "CANARYtok" + "x" * 34
KERNEL_SERVICES = ("kernel-verify", "kernel-agent", "kernel-user-ivan", "kernel-user-anna")


def _config(tmp_path: Path, runtime: str | None = "apple-container", users: list[str] | None = None) -> Path:
    text = (FIXTURES / "config.yaml").read_text(encoding="utf-8")
    if runtime is not None:
        text += f"kernels: {{runtime: {runtime}, host_port_base: 18800}}\n"
    if users is not None:
        lines = ["version: 1", "instance: { url: https://reader.local, data_dir: ./data }", "users:"]
        lines += [f"  - {{handle: {u}, role: learner}}" for u in users]
        text = "\n".join(lines) + "\n" + (f"kernels: {{runtime: {runtime}}}\n" if runtime else "")
    return write_config(tmp_path / "cfg", text)


def _override(tmp_path: Path, handles: list[str]) -> tuple[dict[str, Any], str]:
    from reader.cli.stack import build_override, load_compose_source

    config = write_config(tmp_path / "cfg")
    override = build_override(load_compose_source(COMPOSE), handles, config, runtime="apple-container",
                              host_port_base=18800)
    return override, str(config.parent)


# FR-CLI-4, VEC-CLI-2 (B case), VEC-DEPLOY-4


def test_b_override_for_ivan_equals_vec_deploy_4(tmp_path: Path) -> None:
    override, real_dir = _override(tmp_path, ["ivan"])
    expected = _swap(load_yaml(DEPLOY_FIXTURES / "cli-override-b.example.yaml"), real_dir)
    assert _comparable(override) == _comparable(expected)
    assert not any(name.startswith("kernel-") for name in override["services"])


def test_b_override_for_two_users_is_vec_cli_2_b_case(tmp_path: Path) -> None:
    override, real_dir = _override(tmp_path, ["ivan", "anna"])
    expected = _swap(load_yaml(DEPLOY_FIXTURES / "cli-override-b.example.yaml"), real_dir)
    anna = json.loads(json.dumps(expected["services"]["fwd-user-ivan"]))
    anna["command"] = ["--alias", "kernel-user-anna", "--map", "8888:18806", "--map", "8889:18807"]
    anna["networks"] = {"sb-user-anna": {"aliases": ["kernel-user-anna"]}, "kfwd-egress": {}}
    expected["services"]["fwd-user-anna"] = anna
    expected["services"]["api"]["networks"]["sb-user-anna"] = {}
    expected["networks"]["sb-user-anna"] = {"internal": True}
    assert _comparable(override) == _comparable(expected)


def test_b_override_forwarders_come_from_x_kernel_fwd(tmp_path: Path) -> None:
    from reader.cli.stack import load_compose_source

    override, _ = _override(tmp_path, ["ivan"])
    template = load_compose_source(COMPOSE)["x-kernel-fwd"]
    names = ("fwd-verify", "fwd-agent", "fwd-user-ivan")
    assert {n for n in override["services"] if n.startswith("fwd-")} == set(names)
    for name in names:
        body = dict(override["services"][name])
        body.pop("command")
        body.pop("networks")
        assert body == template


def test_too_many_kernel_services(tmp_path: Path) -> None:
    from reader.cli.errors import CliError

    _override(tmp_path / "six", [f"u{i}" for i in range(6)])        # 8 services pass
    with pytest.raises(CliError) as caught:
        _override(tmp_path / "seven", [f"u{i}" for i in range(7)])  # 9 services
    assert caught.value.code == "too_many_kernels"
    assert "9" in str(caught.value)


def test_docker_override_is_unchanged_by_the_runtime_parameter(tmp_path: Path) -> None:
    from reader.cli.stack import build_override, load_compose_source

    config = write_config(tmp_path / "cfg")
    source = load_compose_source(COMPOSE)
    default = build_override(source, ["ivan"], config)
    assert default == build_override(source, ["ivan"], config, runtime="docker")


# FR-CLI-6: the delivery names


@pytest.mark.parametrize("name", ["kernel-token-kernel-verify", "kernel-token-kernel-agent",
                                  "kernel-token-kernel-user-ivan", "kernel-token-kernel-user-" + "a" * 50])
def test_kernel_token_names_match(name: str) -> None:
    from reader.cli.stack import NAME_PATTERN

    assert NAME_PATTERN.fullmatch(name)


@pytest.mark.parametrize("name", ["kernel-token-kernel-user-", "kernel-token-x",
                                  "kernel-token-kernel-pair-1",  # ADR-0045: the removed pair kernel
                                  "kernel-token-kernel-pair-2",
                                  "kernel-token-kernel-user-" + "a" * 51, "kernel-token-kernel-user-Ivan",
                                  "kernel-token-kernel-user--x"])
def test_other_kernel_token_names_are_refused(name: str) -> None:
    from reader.cli.stack import NAME_PATTERN

    assert not NAME_PATTERN.fullmatch(name)


# FR-CLI-5, VEC-CLI-3 (B case): the plan


def test_b_delivery_plan_adds_one_token_file_per_kernel_to_its_caller(tmp_path: Path) -> None:
    from reader.cli.stack import Rendered, make_plan
    from reader.config import load_config

    cases = load_yaml(FIXTURES / "delivery-plan.yaml")["cases"]
    case = next(c for c in cases if c["id"] == "default-profile")
    config = load_config(_config(tmp_path))
    plan = make_plan(Rendered.parse(case["rendered"]), config)
    tokens = [(d.service, d.uid, d.name) for d in plan.deliveries if d.name.startswith("kernel-token-")]
    assert tokens == [
        ("api", 10001, "kernel-token-kernel-user-anna"), ("api", 10001, "kernel-token-kernel-user-ivan"),
        ("worker", 10001, "kernel-token-kernel-agent"), ("worker", 10001, "kernel-token-kernel-verify"),
    ]
    assert not any(name.startswith("kernel-token-") for name in plan.sources)   # generated, not resolved
    docker_plan = make_plan(Rendered.parse(case["rendered"]), load_config(_config(tmp_path / "d", None)))
    assert not any(d.name.startswith("kernel-token-") for d in docker_plan.deliveries)


# `reader up` under B (FR-CLI-5, FR-CLI-8, FR-CLI-10)


def _b_world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, recorded: str | None = None,
             kernels_served: bool = True) -> World:
    from reader.cli import kernelvm

    world = make_world(tmp_path)
    model = rendered()
    stack(world, model)
    world.runner.on("container", "--version", result=output("version.txt"))
    world.runner.on("container", "system", "status", result=output("system-status-running.json"))
    world.runner.on("container", "ls", result=b"[]")

    def helper(runner: Any, env: Any, source: Path) -> None:
        world.journal.append(("check_helper",))

    def image(runner: Any, env: Any, run_dir: Path) -> None:
        world.journal.append(("ensure_image",))

    monkeypatch.setattr(kernelvm, "check_helper", helper)
    monkeypatch.setattr(kernelvm, "ensure_image", image)
    world.ctx.run_dir.mkdir(parents=True, exist_ok=True)
    if recorded is not None:
        (world.ctx.run_dir / "kernel-runtime").write_text(recorded + "\n")

    def served_file(_call: Any) -> None:
        rows = [{"kernel": k, "vm": f"reader-vec-{k}", "state": "served" if kernels_served else "failed",
                 "network": f"reader-vec-net-{k}", "bridge": "bridge101", "since": 0, "last_error": None}
                for k in KERNEL_SERVICES]
        (world.ctx.run_dir / "kernels.json").write_text(json.dumps(rows))

    world.runner.on("docker", "compose", "up", "-d", handler=served_file)
    return world


def _up(world: World, config: Path) -> int:
    from reader.cli.commands import cmd_up

    return int(cmd_up(world.ctx, config))


def _at(journal: list[tuple[Any, ...]], *prefix: str) -> int:
    for i, entry in enumerate(journal):
        if entry[: len(prefix)] == prefix or (
            entry[:1] == ("run",) == prefix[:1] and _has(entry[1:], prefix[1:])
        ):
            return i
    raise AssertionError(f"{prefix} not in the journal")


def _has(argv: tuple[Any, ...], tokens: tuple[str, ...]) -> bool:
    it = iter(argv)
    return all(any(t == a for a in it) for t in tokens)


def test_up_under_b_order_and_no_kernels_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = _b_world(tmp_path, monkeypatch)
    assert _up(world, _config(tmp_path)) == 0
    j = world.journal
    order = [
        _at(j, "run", "docker", "compose", "build"),
        _at(j, "run", "container", "--version"),
        _at(j, "check_helper"),
        _at(j, "ensure_image"),
        _at(j, "run", "docker", "info"),
        _at(j, "spawn"),
        _at(j, "ready"),
        _at(j, "run", "docker", "compose", "up", "-d"),
    ]
    assert order == sorted(order)
    assert _at(j, "run", "container", "ls") < _at(j, "spawn")      # the default-network guard (FR-CLI-26 e)
    for argv in world.runner.argvs("docker", "compose"):
        if "-f" not in argv:  # project-scoped calls (rm -sf) take no profile
            continue
        assert "kernels" not in argv
        # mcp_profile_revision, apple-container: mcp is still an active profile on the compose argv
        assert [argv[i + 1] for i, a in enumerate(argv) if a == "--profile"] == ["agents", "mcp"]
    assert (world.ctx.run_dir / "kernel-runtime").read_text() == "apple-container\n"
    spawned = world.spawner.spawned[0]["argv"]
    kernels = json.loads(spawned[spawned.index("--kernels") + 1])
    assert kernels["anchor"] == "stack"
    assert kernels["host_port_base"] == 18800
    assert [k["kernel"] for k in kernels["services"]] == list(KERNEL_SERVICES)
    assert not any(a.startswith("container") and "build" in a for a in spawned)
    assert not world.runner.argvs("container", "build")


def test_failing_precondition_starts_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = _b_world(tmp_path, monkeypatch)
    world.runner.on("container", "system", "status", result=(1, output("system-status-stopped.json"), b""))
    assert _up(world, _config(tmp_path)) == 1
    assert "container_stopped" in world.err
    assert world.spawner.spawned == []
    assert not world.runner.argvs("docker", "compose", "up")


def test_running_default_network_vm_refuses_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = _b_world(tmp_path, monkeypatch)
    world.runner.on("container", "ls", result=output("ls.json"))
    assert _up(world, _config(tmp_path)) == 1
    assert "default_network_vm" in world.err
    assert world.spawner.spawned == []


def test_up_under_docker_runs_no_b_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = _b_world(tmp_path, monkeypatch)
    assert _up(world, _config(tmp_path, runtime=None)) == 0
    assert not world.runner.argvs("container")
    assert not world.runner.argvs("sudo")
    assert ("check_helper",) not in world.journal
    assert ("ensure_image",) not in world.journal
    assert any("kernels" in argv for argv in world.runner.argvs("docker", "compose", "up"))
    spawned = world.spawner.spawned[0]["argv"]
    assert "--kernels" not in spawned
    assert (world.ctx.run_dir / "kernel-runtime").read_text() == "docker\n"


def test_switch_docker_to_b_withdraws_kernel_services_before_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _b_world(tmp_path, monkeypatch, recorded="docker")
    assert _up(world, _config(tmp_path)) == 0
    rm = _at(world.journal, "run", "docker", "compose", "-p", "reader-vec", "rm", "-sf")
    assert rm < _at(world.journal, "run", "docker", "compose", "up", "-d")
    argv = world.runner.argvs("docker", "compose", "-p", "reader-vec", "rm", "-sf")[0]
    assert set(KERNEL_SERVICES) <= set(argv)


def test_switch_b_to_docker_deletes_vms_and_helper_anchor_before_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _b_world(tmp_path, monkeypatch, recorded="apple-container")
    vm = {"id": "reader-vec-kernel-verify", "configuration": {"id": "reader-vec-kernel-verify", "labels": {
        "org.reader-ai.project": "reader-vec", "org.reader-ai.kernel": "kernel-verify"},
        "networks": [{"network": "reader-vec-net-kernel-verify"}]}, "status": {"state": "running"}}
    world.runner.on("container", "ls", result=json.dumps([vm]).encode())
    net = json.loads(output("network-inspect.json"))
    world.runner.on("container", "network", "ls", result=json.dumps(net).encode())
    assert _up(world, _config(tmp_path, runtime="docker")) == 0
    up = _at(world.journal, "run", "docker", "compose", "up", "-d")
    assert _at(world.journal, "run", "container", "delete", "--force", "reader-vec-kernel-verify") < up
    assert _at(world.journal, "run", "container", "network", "delete", "reader-vec-net-kernel-verify") < up
    assert _at(world.journal, "run", "sudo", "-n", "/usr/local/sbin/reader-kernel-pf", "down", "stack") < up
    rm = world.runner.argvs("docker", "compose", "-p", "reader-vec", "rm", "-sf")[0]
    assert {"fwd-verify", "fwd-agent", "fwd-user-ivan", "fwd-user-anna"} <= set(rm)


def test_no_switch_no_withdrawal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = _b_world(tmp_path, monkeypatch, recorded="apple-container")
    assert _up(world, _config(tmp_path)) == 0
    assert not world.runner.argvs("docker", "compose", "-p", "reader-vec", "rm")
    assert not world.runner.argvs("container", "delete")


def test_up_waits_for_every_kernel_served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = _b_world(tmp_path, monkeypatch, kernels_served=False)
    assert _up(world, _config(tmp_path)) == 1
    assert "kernel" in world.err
    assert world.clock.now >= 180
    assert not any(p.terminated for p in world.spawner.procs)     # the watcher stays running


# `reader down` under B (FR-CLI-7)


def test_down_under_b_order_and_failures(tmp_path: Path) -> None:
    world = make_world(tmp_path)
    world.ctx.run_dir.mkdir(parents=True)
    (world.ctx.run_dir / "project").write_text("reader-vec\n")
    (world.ctx.run_dir / "kernel-runtime").write_text("apple-container\n")
    vms = [{"id": f"reader-vec-{k}", "configuration": {"id": f"reader-vec-{k}", "labels": {
        "org.reader-ai.project": "reader-vec", "org.reader-ai.kernel": k}}, "status": {"state": "running"}}
        for k in ("kernel-verify", "kernel-agent")]
    world.runner.on("container", "ls", result=json.dumps(vms).encode())
    nets = [{"id": f"reader-vec-net-{k}", "config": {"labels": {"org.reader-ai.project": "reader-vec",
             "org.reader-ai.kernel": k}}} for k in ("kernel-verify", "kernel-agent")]
    world.runner.on("container", "network", "ls", result=json.dumps(nets).encode())
    world.runner.on("container", "delete", "--force", "reader-vec-kernel-verify", result=1)   # one fails
    from reader.cli.commands import cmd_down

    with held_lock(world.ctx.run_dir, pid=4242):
        code = cmd_down(world.ctx, tmp_path / "missing.yaml")
    assert code != 0
    j = world.journal
    order = [
        _at(j, "kill"),
        _at(j, "run", "container", "delete", "--force", "reader-vec-kernel-verify"),
        _at(j, "run", "container", "delete", "--force", "reader-vec-kernel-agent"),
        _at(j, "run", "container", "network", "delete", "reader-vec-net-kernel-verify"),
        _at(j, "run", "sudo", "-n", "/usr/local/sbin/reader-kernel-pf", "down", "stack"),
        _at(j, "run", "docker", "compose", "-p", "reader-vec", "down"),
    ]
    assert order == sorted(order)


def test_down_under_docker_runs_no_b_call(tmp_path: Path) -> None:
    world = make_world(tmp_path)
    world.ctx.run_dir.mkdir(parents=True)
    (world.ctx.run_dir / "project").write_text("reader-vec\n")
    from reader.cli.commands import cmd_down

    assert cmd_down(world.ctx, tmp_path / "missing.yaml") == 0
    assert not world.runner.argvs("container")
    assert not world.runner.argvs("sudo")


# `reader status` under B (FR-CLI-13)


def _status(tmp_path: Path, states: list[str]) -> tuple[int, World]:
    world = make_world(tmp_path)
    model = rendered()
    world.ctx.run_dir.mkdir(parents=True)
    (world.ctx.run_dir / "project").write_text("reader-vec\n")
    (world.ctx.run_dir / "kernel-runtime").write_text("apple-container\n")
    rows = [{"kernel": k, "vm": f"reader-vec-{k}", "state": s, "network": f"reader-vec-net-{k}",
             "bridge": "bridge101", "since": 1.0, "last_error": None if s == "served" else "pf_not_active"}
            for k, s in zip(KERNEL_SERVICES, states, strict=False)]
    (world.ctx.run_dir / "kernels.json").write_text(json.dumps(rows))
    world.runner.on("docker", "compose", "ps", result=ps_lines(
        {s: ("running", "healthy") for s in model["services"]}))
    from reader.cli.commands import cmd_status

    with held_lock(world.ctx.run_dir):
        code = cmd_status(world.ctx, tmp_path / "missing.yaml", as_json=True)
    return code, world


def test_status_reads_kernels_json_and_a_failed_kernel_sets_bit_1(tmp_path: Path) -> None:
    code, world = _status(tmp_path, ["served"] * 5)
    body = json.loads(world.out)
    assert [k["kernel"] for k in body["kernels"]] == list(KERNEL_SERVICES)
    assert code & 1 == 0
    code, world = _status(tmp_path / "2", ["served", "failed", "served", "served", "served"])
    assert code & 1 == 1
    assert json.loads(world.out)["kernels"][1]["state"] == "failed"


def test_status_text_prints_one_line_per_kernel(tmp_path: Path) -> None:
    world = make_world(tmp_path)
    world.ctx.run_dir.mkdir(parents=True)
    (world.ctx.run_dir / "project").write_text("reader-vec\n")
    (world.ctx.run_dir / "kernel-runtime").write_text("apple-container\n")
    (world.ctx.run_dir / "kernels.json").write_text(json.dumps([{"kernel": "kernel-verify", "vm": "v",
        "state": "starting", "network": "n", "bridge": None, "since": 1.0, "last_error": None}]))
    world.runner.on("docker", "compose", "ps", result=ps_lines({"api": ("running", "healthy")}))
    from reader.cli.commands import cmd_status

    cmd_status(world.ctx, tmp_path / "missing.yaml")
    assert "kernel-verify: starting" in world.out


# `reader doctor` under B (FR-CLI-15)


def _doctor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, runtime: str | None, **breaks: bool
) -> dict[str, Any]:
    from reader.cli import kernelvm
    from reader.cli.errors import CliError

    world = make_world(tmp_path)
    stack(world, rendered(agents=True), volume_exists=True)
    world.runner.on("docker", "compose", "version", result=b"5.6.1\n")
    old = b"container CLI version 1.6.0\n"
    world.runner.on("container", "--version", result=old if breaks.get("version") else output("version.txt"))
    world.runner.on("container", "system", "status", result=(1, output("system-status-stopped.json"), b"")
                    if breaks.get("stopped") else output("system-status-running.json"))
    world.runner.on("container", "ls", result=output("ls.json") if breaks.get("default") else b"[]")
    world.runner.on("docker", "image", "inspect", "reader-kernel:local",
                    result=1 if breaks.get("image") else b"sha256:abc\n")

    def helper(runner: Any, env: Any, source: Path) -> None:
        if breaks.get("helper"):
            raise CliError("pf_helper_missing", "run sudo bash deploy/host/kernel-pf-install.sh once")

    monkeypatch.setattr(kernelvm, "check_helper", helper)
    monkeypatch.setattr(kernelvm, "port_free", lambda port: not breaks.get("port"))
    from reader.cli.app import main

    config = _config(tmp_path, runtime=runtime)
    main(["doctor", "--json", "--config", str(config)], ctx=world.ctx)
    return {c["name"]: c for c in json.loads(world.out)}


B_CHECKS = ("container", "container-system", "pf-helper", "default-network", "kernel-ports", "kernel-image")


def test_doctor_under_b_all_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    checks = _doctor(tmp_path, monkeypatch, "apple-container")
    for name in B_CHECKS:
        assert checks[name]["ok"] is True, checks[name]


@pytest.mark.parametrize(("brk", "name"), [
    ("version", "container"), ("stopped", "container-system"), ("helper", "pf-helper"),
    ("default", "default-network"), ("port", "kernel-ports"), ("image", "kernel-image"),
])
def test_doctor_under_b_each_check_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, brk: str, name: str
) -> None:
    checks = _doctor(tmp_path, monkeypatch, "apple-container", **{brk: True})
    assert checks[name]["ok"] is False
    assert all(checks[n]["ok"] for n in B_CHECKS if n != name)


def test_doctor_under_docker_skips_the_b_checks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    checks = _doctor(tmp_path, monkeypatch, None, version=True, stopped=True, helper=True)
    for name in B_CHECKS:
        assert checks[name] == {"name": name, "ok": True, "detail": "runtime docker"}


# INV-CLI-1, INV-CLI-2: kernel tokens reach only the two delivery stdins


def test_kernel_tokens_only_on_the_two_delivery_stdins(tmp_path: Path) -> None:
    """The watcher with a B driver over a fake host: canary tokens appear only on the stdin of the kernel's
    `container exec -i` and the caller's `docker exec -i`, never in argv, env, a log or a file."""
    import logging

    from reader.cli import kernelvm
    from reader.cli.stack import Delivery
    from reader.cli.watcher import Watcher
    from reader.config import Secret

    from .kernelvm_fakes import HostWorld

    tokens = iter(f"CANARY{i:037d}" for i in range(1000))
    host = HostWorld()
    container_ids = {"api": "c-api", "worker": "c-worker"}
    log_path = tmp_path / "logs"
    log_path.mkdir()
    handler = logging.FileHandler(log_path / "watcher.log")
    logging.getLogger("reader.cli").addHandler(handler)
    logging.getLogger("reader.cli").setLevel(logging.DEBUG)

    class Both:
        """docker calls go to the watcher's fake, container/sudo/ifconfig to the host."""

        def __init__(self) -> None:
            self.calls: list[tuple[list[str], dict[str, str], bytes | None]] = []

        def run(
            self, argv: Any, *, env: Any, stdin: bytes | None = None, timeout: float | None = None
        ) -> Any:
            from reader.cli.runner import Result

            argv = [str(a) for a in argv]
            self.calls.append((argv, dict(env), stdin))
            if argv[:2] == ["docker", "ps"]:
                service = next(a.split("=")[-1] for a in argv if "com.docker.compose.service=" in a)
                return Result(0, (container_ids.get(service, "") + "\n").encode(), b"")
            if argv[:1] == ["docker"]:
                return Result(0, b"", b"")
            return host.run(argv, env=env, stdin=stdin, timeout=timeout)

        def stream(self, argv: Any, *, env: Any) -> Any:
            raise AssertionError

    both = Both()
    deliveries = [Delivery("api", 10001, "db-password")]
    with writes() as written:
        watcher = Watcher(runner=both, env={"PATH": "/usr/bin"}, project="reader-vec", deliveries=deliveries,
                          values={"db-password": Secret("db-canary")}, submit=lambda job: job(),
                          sleep=lambda _s: None)
        specs = kernelvm.plan("reader-vec", ["ivan"], 18800)
        driver = watcher.attach_kernels(specs, anchor="stack", run_dir=tmp_path / "run",
                                        token_factory=lambda: next(tokens), submit=lambda fn: fn(),
                                        sleep=lambda _s: None)
        (tmp_path / "run").mkdir(exist_ok=True)
        driver.prepare()
        driver.step()
        host.stop_vm("reader-vec-kernel-user-ivan")
        driver.step()
        watcher.deliver("c-api", "api")          # a caller restart: db-password and the current tokens
    logging.getLogger("reader.cli").removeHandler(handler)
    handler.close()
    canary_calls = [(argv, stdin) for argv, env, stdin in both.calls if stdin and b"CANARY" in stdin]
    assert canary_calls
    for argv, _stdin in canary_calls:
        assert argv[:3] in (["container", "exec", "-i"], ["docker", "exec", "-i"])
    for argv, env, _stdin in both.calls:
        assert "CANARY" not in " ".join(argv)
        assert "CANARY" not in json.dumps(env)
    for path in written:
        if os.path.isfile(path):
            assert b"CANARY" not in Path(path).read_bytes(), path
    for path in (tmp_path / "run").glob("*"):
        assert b"CANARY" not in path.read_bytes()
    assert b"CANARY" not in (log_path / "watcher.log").read_bytes()
    states = json.loads((tmp_path / "run" / "kernels.json").read_text())
    assert oct((tmp_path / "run" / "kernels.json").stat().st_mode & 0o777) == "0o600"
    assert {r["kernel"] for r in states} == {s.kernel for s in specs}
    caller_writes = [argv for argv, _e, stdin in both.calls if argv[:2] == ["docker", "exec"] and stdin
                     and b"CANARY" in stdin]
    assert any("kernel-token-kernel-user-ivan" in argv for argv in caller_writes)

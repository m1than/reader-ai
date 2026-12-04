# @trace FR-DEPLOY-8, INV-DEPLOY-8, VEC-DEPLOY-3, VEC-DEPLOY-4
"""OPS-DEPLOY [config]: the x-kernel template and the equality of every kernel service; under runtime B
(ADR-0042) the equality of every forwarder."""

from typing import Any

from .conftest import b_render, forwarders, full_render, kernel_services, requires_docker_cli, tmpfs_map

pytestmark = requires_docker_cli

GIB2 = "2147483648"
LITERAL: dict[str, Any] = {
    "image": "reader-kernel:local",
    "user": "1000:1000",
    "read_only": True,
    "cap_drop": ["ALL"],
    "security_opt": ["no-new-privileges:true"],
    "mem_limit": GIB2,
    "memswap_limit": GIB2,
    "cpus": 2,
    "pids_limit": 256,
    "restart": "always",
    "profiles": ["kernels"],
    "healthcheck": {"test": ["CMD", "/usr/local/bin/reader-kernel-health"]},
}
LITERAL_TMPFS = {
    "/home/lab": {"noexec", "size=256m", "uid=1000"},
    "/tmp": {"noexec", "size=256m", "uid=1000"},  # noqa: S108 - a mount point inside the container
    "/run/evcxr": {"exec", "nosuid", "nodev", "size=1g", "uid=1000"},
}
FORBIDDEN = ("secrets", "volumes", "ports", "environment")
RENDER_KEYS = {"tmpfs", "networks", "command", "entrypoint"}  # command/entrypoint: null, added by Compose


def _without_networks(svc: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in svc.items() if k != "networks"}


def test_x_kernel_template_present() -> None:
    model = full_render()
    template = model["x-kernel"]
    assert template["image"] == "reader-kernel:local"
    assert template["mem_limit"] == template["memswap_limit"]


def test_all_kernel_services_equal_except_networks() -> None:
    kernels = kernel_services(full_render())
    assert set(kernels) == {"kernel-verify", "kernel-agent", "kernel-pair-1", "kernel-user-ivan"}
    shapes = [_without_networks(svc) for svc in kernels.values()]
    assert all(shape == shapes[0] for shape in shapes)


def test_one_kernel_equals_the_spec_literals() -> None:
    svc = kernel_services(full_render())["kernel-verify"]
    assert {k: svc.get(k) for k in LITERAL} == LITERAL
    assert tmpfs_map(svc) == LITERAL_TMPFS
    assert set(svc) == set(LITERAL) | RENDER_KEYS, set(svc) ^ (set(LITERAL) | RENDER_KEYS)
    assert svc["command"] is None
    assert svc["entrypoint"] is None


def test_kernels_carry_no_secrets_volumes_ports_or_env() -> None:
    for name, svc in kernel_services(full_render()).items():
        assert not any(svc.get(k) for k in FORBIDDEN), name


# INV-DEPLOY-8 under B (ADR-0042): forwarders instead of kernel services -------------------------------------

MIB64 = "67108864"
FWD_LITERAL: dict[str, Any] = {
    "image": "reader-kernel-fwd:local",
    "pull_policy": "build",
    "user": "65532:65532",
    "read_only": True,
    "cap_drop": ["ALL"],
    "security_opt": ["no-new-privileges:true"],
    "mem_limit": MIB64,
    "memswap_limit": MIB64,
    "cpus": 0.5,
    "pids_limit": 64,
    "restart": "always",
    "init": True,
}
FWD_HEALTH_TEST = ["CMD", "python3", "-I", "/opt/reader/kernel_fwd.py", "--health"]
FWD_FORBIDDEN = ("secrets", "volumes", "ports", "environment", "tmpfs")
FWD_RENDER_KEYS = {"build", "healthcheck", "networks", "command", "entrypoint"}


def _without(svc: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {k: v for k, v in svc.items() if k not in keys}


def test_b_has_no_kernel_service_and_equal_forwarders() -> None:
    model = b_render()
    assert not kernel_services(model)
    fwds = forwarders(model)
    assert set(fwds) == {"fwd-verify", "fwd-agent", "fwd-pair-1", "fwd-user-ivan"}
    shapes = [_without(svc, "networks", "command") for svc in fwds.values()]
    assert all(shape == shapes[0] for shape in shapes)


def test_b_one_forwarder_equals_the_spec_literals() -> None:
    model = b_render()
    svc = forwarders(model)["fwd-verify"]
    assert {k: svc.get(k) for k in FWD_LITERAL} == FWD_LITERAL
    assert set(svc) == set(FWD_LITERAL) | FWD_RENDER_KEYS, set(svc) ^ (set(FWD_LITERAL) | FWD_RENDER_KEYS)
    assert svc["build"]["dockerfile"] == "deploy/images/kernel-fwd.Dockerfile"
    health = svc["healthcheck"]
    assert health["test"] == FWD_HEALTH_TEST
    postgres = model["services"]["postgres"]["healthcheck"]  # FR-DEPLOY-11's timing
    timing = {k: v for k, v in health.items() if k != "test"}
    assert timing == {k: v for k, v in postgres.items() if k != "test"}
    assert svc["entrypoint"] is None
    assert "profiles" not in svc


def test_b_forwarders_carry_no_secrets_volumes_ports_env_or_tmpfs() -> None:
    for name, svc in forwarders(b_render()).items():
        assert not any(svc.get(k) for k in FWD_FORBIDDEN), name

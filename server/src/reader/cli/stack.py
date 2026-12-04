"""The rendered Compose model, the in-memory override and the delivery plan (FR-CLI-3, FR-CLI-4, FR-CLI-5)."""

import copy
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, cast

from ruamel.yaml import YAML

from reader.cli.errors import CliError
from reader.config import ReaderConfig, SecretRef, secret_file_name

DELIVERY_SCRIPT: Final = (
    'umask 077; cat > "/run/secrets/.$1.tmp" && mv "/run/secrets/.$1.tmp" "/run/secrets/$1"'
)
NAME_PATTERN: Final = re.compile(
    r"db-password|(?:env|hostfile|keychain|op)-[0-9a-f]{32}"
    # FR-CLI-6 (kernel runtime B): the callers' kernel token files (FR-CLI-28)
    r"|kernel-token-(?:kernel-verify|kernel-agent|kernel-pair-1|kernel-user-[a-z0-9][a-z0-9-]{0,49})"
)
KERNEL_TOKEN_PREFIX: Final = "kernel-token-"  # noqa: S105 - a file name prefix, not a token
APPLE_CONTAINER: Final = "apple-container"
HANDLE_PATTERN: Final = re.compile(r"[a-z0-9][a-z0-9-]*")
HANDLE_MAX: Final = 50  # `kernel-user-` (12) + 50 stays within a 63-character DNS label
DB_PASSWORD: Final = "db-password"  # noqa: S105 - a file name under /run/secrets, not a password
# FR-DEPLOY-10 (b), FR-DEPLOY-16 (e): the db-password consumers
DB_CONSUMERS: Final = ("postgres", "api", "worker", "worker-judge", "mcp")
TOKEN_CONSUMER: Final = "agent-proxy"  # noqa: S105 - a service name
# FR-CLI-4: the reader.yaml bind
CONFIG_ROLES: Final = ("api", "worker", "worker-judge", "mcp", "agent-proxy")
CONFIG_TARGET: Final = "/etc/reader/reader.yaml"
DASHBOARD_PORT: Final = "127.0.0.1:8443:8443"  # FR-CLI-22 (SRV-OBS FR-OBS-9)
JAEGER_PORT: Final = "127.0.0.1:8444:8444"  # FR-CLI-22 (SRV-OBS FR-OBS-19, ADR-0033)
_USER: Final = re.compile(r"(\d+)(?::\d+)?")


def check_handle(handle: str) -> None:
    if len(handle) > HANDLE_MAX or not HANDLE_PATTERN.fullmatch(handle):
        raise CliError(
            "bad_handle", f"user handle {handle!r} must match [a-z0-9][a-z0-9-]* and be at most 50 long"
        )


def check_config_path(path: Path) -> Path:
    """The --config path as the bind source: resolved (so absolute) and free of `$` (Compose interpolates)."""
    resolved = Path(path).resolve(strict=True)
    if "$" in str(resolved):
        raise CliError(
            "config_path_interpolates", "the reader.yaml path contains '$', which Compose would interpolate"
        )
    return resolved


def load_compose_source(path: Path) -> dict[str, Any]:
    """deploy/compose.yaml as written (not rendered): the `x-kernel` template lives only here (FR-CLI-4)."""
    data = YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise CliError("bad_compose", f"{path} is not a mapping")
    return cast(dict[str, Any], data)


KFWD_EGRESS: Final = {  # OPS-DEPLOY FR-DEPLOY-18: forwarders only, inter-container traffic off
    "internal": False,
    "driver_opts": {"com.docker.network.bridge.enable_icc": "false"},
    "ipam": {"config": [{"subnet": "10.230.9.0/24"}]},
}


def _forwarders(source: Mapping[str, Any], handles: list[str], host_port_base: int) -> dict[str, Any]:
    """FR-CLI-4 under B: one forwarder per kernel service (OPS-DEPLOY FR-DEPLOY-17, -18) with FR-CLI-26's
    ports."""
    from reader.cli.kernelvm import plan

    template = source.get("x-kernel-fwd")
    if not isinstance(template, Mapping):
        raise CliError("bad_compose", "compose.yaml has no x-kernel-fwd template")
    services: dict[str, Any] = {}
    for spec in plan("", handles, host_port_base):
        services[spec.forwarder] = {
            **copy.deepcopy(dict(template)),
            "command": ["--alias", spec.kernel, "--map", f"8888:{spec.gateway_port}",
                        "--map", f"8889:{spec.control_port}"],
            "networks": {spec.compose_network: {"aliases": [spec.kernel]}, "kfwd-egress": {}},
        }
    return services


def build_override(
    source: Mapping[str, Any], handles: Iterable[str], config_path: Path, *, observability: bool = False,
    runtime: str = "docker", host_port_base: int = 18800,
) -> dict[str, Any]:
    template = source.get("x-kernel")
    if not isinstance(template, Mapping):
        raise CliError("bad_compose", "compose.yaml has no x-kernel template")
    handles = list(handles)
    services: dict[str, Any] = {}
    networks: dict[str, Any] = {}
    for handle in handles:
        check_handle(handle)
        network = f"sb-user-{handle}"
        if runtime != APPLE_CONTAINER:
            services[f"kernel-user-{handle}"] = {**copy.deepcopy(dict(template)), "networks": [network]}
        networks[network] = {"internal": True}
    if runtime == APPLE_CONTAINER:  # FR-CLI-4 revision: forwarders instead of kernel services
        services.update(_forwarders(source, handles, host_port_base))
        networks["kfwd-egress"] = copy.deepcopy(KFWD_EGRESS)
    for role in CONFIG_ROLES:
        bind = {
            "type": "bind",
            "source": str(config_path),
            "target": CONFIG_TARGET,
            "read_only": True,
            "bind": {"create_host_path": False},
        }
        services[role] = {"volumes": [bind]}
    services["api"]["networks"] = {f"sb-user-{h}": {} for h in handles}
    if observability:  # FR-CLI-22: the dashboard's loopback port, only while the profile is active
        services["caddy"] = {"ports": [DASHBOARD_PORT, JAEGER_PORT]}
    return {"services": services, "networks": networks}


def numeric_uid(user: object) -> int | None:
    match = _USER.fullmatch(user) if isinstance(user, str) else None
    return int(match.group(1)) if match else None


@dataclass(frozen=True)
class Rendered:
    """The parts of `docker compose config --format json` that `reader` reads (FR-CLI-3)."""

    name: str
    pgdata_volume: str
    services: Mapping[str, Mapping[str, Any]]
    volumes: Mapping[str, Mapping[str, Any]]

    @classmethod
    def parse(cls, data: Mapping[str, Any]) -> Rendered:
        name = data.get("name")
        volumes = data.get("volumes") or {}
        pgdata = volumes.get("pgdata") if isinstance(volumes, Mapping) else None
        pgdata_name = pgdata.get("name") if isinstance(pgdata, Mapping) else None
        if not isinstance(name, str) or not name:
            raise CliError("bad_model", "the rendered model has no project name")
        if not isinstance(pgdata_name, str) or not pgdata_name:
            raise CliError("bad_model", "the rendered model has no pgdata volume name")
        services = data.get("services") or {}
        return cls(name, pgdata_name, dict(services), dict(volumes))

    def image(self, service: str) -> str:
        image = self.services.get(service, {}).get("image")
        if not isinstance(image, str):
            raise CliError("bad_model", f"service {service} has no image")
        return image

    def uid(self, service: str) -> int:
        uid = numeric_uid(self.services[service].get("user"))
        if uid is None:
            raise CliError("no_uid", f"consumer {service} has no numeric user in the rendered model")
        return uid


@dataclass(frozen=True)
class Delivery:
    service: str
    uid: int
    name: str


@dataclass(frozen=True)
class Plan:
    deliveries: tuple[Delivery, ...]
    sources: Mapping[str, SecretRef | None]  # file name -> reference; None is the generated DB password


def make_plan(model: Rendered, config: ReaderConfig) -> Plan:
    """Who gets which file (FR-CLI-5): only consumers present in the rendered active model."""
    tokens: list[SecretRef] = [p.token for u in config.users for p in u.providers]
    for ref in tokens:
        if ref.scheme == "file":
            raise CliError("not_deliverable", f"{ref} is resolved inside a container, not on the host")
    deliveries: set[Delivery] = set()
    sources: dict[str, SecretRef | None] = {}
    for service in DB_CONSUMERS:
        if service in model.services:
            deliveries.add(Delivery(service, model.uid(service), DB_PASSWORD))
            sources[DB_PASSWORD] = None
    if config.kernels.runtime == APPLE_CONTAINER:
        # FR-CLI-5 revision: each kernel's token file for its caller; generated by the watcher's driver
        # (FR-CLI-28), never resolved, so it has no source.
        from reader.cli.kernelvm import kernel_services

        for kernel, caller in kernel_services([u.handle for u in config.users]):
            if caller in model.services:
                deliveries.add(Delivery(caller, model.uid(caller), KERNEL_TOKEN_PREFIX + kernel))
    if TOKEN_CONSUMER in model.services:
        uid = model.uid(TOKEN_CONSUMER)
        for ref in tokens:
            name = secret_file_name(ref)
            deliveries.add(Delivery(TOKEN_CONSUMER, uid, name))
            sources[name] = ref
    ordered = tuple(sorted(deliveries, key=lambda d: (d.service, d.name)))
    return Plan(ordered, dict(sorted(sources.items())))


def volume_user(model: Rendered, key: str) -> str:
    """`--user` for a one-off on volume `key` (FR-CLI-17): the mounting services' common user, or 0:0 when
    none declares one. Disagreement refuses."""
    users: list[object] = []
    for body in model.services.values():
        for mount in body.get("volumes") or []:
            if isinstance(mount, Mapping) and mount.get("type") == "volume" and mount.get("source") == key:
                users.append(body.get("user"))
    distinct = set(users)
    if not users:
        raise CliError("volume_unmounted", f"no service mounts volume {key}")
    if distinct == {None}:
        return "0:0"
    if len(distinct) == 1 and isinstance(users[0], str):
        return users[0]
    raise CliError("volume_users_disagree", f"the services mounting volume {key} disagree on their user")

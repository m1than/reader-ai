"""The backup-restore drill on a throwaway Compose project (FR-CLI-17, FR-CLI-18; the stage-1 exit).

[docker], opt-in: runs only with READER_TEST_DRILL=1 and the local images reader-server:local,
reader-postgres:local and reader-caddy:local (built by `reader up`; the drill never builds, pulls or tags
one). `reader up`, `backup`, `down` and `restore` run in process on project `restore-seed-<8 hex>`, generated
here from a compose file in a temporary directory: no host port, its own run, log and backup directories, an
in-memory keyring whose database password `reader up` generates (never the owner's Keychain), the label
`restore-seed` on every container and volume, the project name as prefix of every network (the override's
`sb-user-<handle>` networks carry no other label). `throwaway()` and `own_volumes()` assert, before every
destructive step, that nothing outside that project is touched; the owner's project `reader` and its volumes
never are. Services: postgres, api, worker and caddy only. After a killed run, remove by hand what carries the
label `restore-seed` and the networks named `restore-seed-*`.

With READER_DRILL_REPORT=<file> the steps' results are written there as JSON for e2e/live/stage-1.sh --drill:
step names, booleans and table names with row counts, never a value.

@trace FR-CLI-17, FR-CLI-18
"""

from __future__ import annotations

import io
import json
import os
import re
import secrets
import stat
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("READER_TEST_DRILL") != "1",
    reason="the throwaway drill runs only with READER_TEST_DRILL=1",
)

PREFIX = "restore-seed-"
PROJECT = re.compile(r"restore-seed-[0-9a-f]{8}")
LABEL = "restore-seed"
OWNER_PROJECT = "reader"
IMAGES = ("reader-server:local", "reader-postgres:local", "reader-caddy:local")
NEVER = "restore-seed-never"  # a profile no command activates: the template and the roles the drill omits
COMPOSE = """\
name: {name}
x-health: &health {{ interval: 2s, timeout: 2s, retries: 3, start_period: 60s }}
x-kernel:
  image: reader-server:local
  profiles: [{never}]
  labels: {{ {label}: drill }}
x-server: &server
  image: reader-server:local
  user: "10001:10001"
  read_only: true
  tmpfs:
    - /home/reader:size=64m,uid=10001,mode=0700
    - /tmp:size=64m,uid=10001
    - /run/secrets:uid=10001,mode=0700,size=256k
  cap_drop: [ALL]
  security_opt: ["no-new-privileges:true"]
  environment: {{ READER_CONFIG: /etc/reader/reader.yaml }}
  labels: {{ {label}: drill }}
  networks: {{ core: {{}} }}
  depends_on: {{ postgres: {{ condition: service_healthy }} }}
services:
  postgres:
    image: reader-postgres:local
    user: "999:999"
    read_only: true
    tmpfs:
      - /var/run/postgresql:uid=999,mode=0775
      - /tmp:uid=999
      - /run/secrets:uid=999,mode=0700,size=256k
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    labels: {{ {label}: drill }}
    volumes: [pgdata:/var/lib/postgresql]
    networks: {{ core: {{}} }}
    healthcheck: {{ <<: *health, test: [CMD, pg_isready, -h, 127.0.0.1, -U, postgres] }}
  api:
    <<: *server
    command: [reader-server, --role, api, --bind, "0.0.0.0:8000"]
    volumes: [blobs:/var/lib/reader/blobs]
    healthcheck: {{ <<: *health, test: [CMD, reader-server, --role, api, --healthcheck] }}
  worker:
    <<: *server
    command: [reader-server, --role, worker]
    volumes: [blobs:/var/lib/reader/blobs]
    healthcheck: {{ <<: *health, test: [CMD, reader-server, --role, worker, --healthcheck] }}
  caddy:
    image: reader-caddy:local
    labels: {{ {label}: drill }}
    volumes: [caddy_data:/data, caddy_config:/config]
    networks: {{ core: {{}} }}
    healthcheck: {{ test: [CMD, wget, -q, -O, /dev/null, "http://127.0.0.1:2019/config/"] }}
  worker-judge: {{ <<: *server, profiles: [{never}] }}
  mcp: {{ <<: *server, profiles: [{never}] }}
  agent-proxy: {{ <<: *server, profiles: [{never}] }}
networks:
  core: {{ internal: true, labels: {{ {label}: drill }} }}
volumes:
  pgdata: {{ labels: {{ org.reader-ai.backup: include, {label}: drill }} }}
  blobs: {{ labels: {{ org.reader-ai.backup: include, {label}: drill }} }}
  caddy_data: {{ labels: {{ org.reader-ai.backup: exclude, {label}: drill }} }}
  caddy_config: {{ labels: {{ org.reader-ai.backup: include, {label}: drill }} }}
"""
CONFIG = """\
version: 1
instance: { url: "https://localhost", data_dir: ./data }
users:
  - { handle: drill-owner, role: owner }
  - { handle: live-check, role: learner }
"""
PASSKEY_SQL = (
    "INSERT INTO webauthn_credentials (credential_id, owner_id, public_key, sign_count, aaguid, backed_up)"
    " SELECT '\\xd1d1'::bytea, id, '\\x00'::bytea, 0, gen_random_uuid(), false FROM users"
    " WHERE handle = 'live-check'"
)
PASSKEY_COUNT_SQL = (
    "SELECT count(*) FROM webauthn_credentials c JOIN users u ON u.id = c.owner_id"
    " WHERE u.handle = 'live-check' AND c.credential_id = '\\xd1d1'::bytea"
)
TABLE_ROWS_SQL = (  # every table holding rows, as `name|count` lines (names come from pg_tables)
    "SELECT tablename || '|' || (xpath('/row/c/text()', query_to_xml("
    "format('SELECT count(*) AS c FROM %I.%I', schemaname, tablename), false, true, '')))[1]::text"
    " FROM pg_tables WHERE schemaname NOT IN ('pg_catalog', 'information_schema') ORDER BY tablename"
)
BLOB = b"restore-seed drill blob\n"
LABELS = (  # e2e/live/stage-1.sh --drill reads these keys
    "reader backup",
    "backup files are 0600",
    "restore refuses a stack holding data",
    "fresh stack (volumes recreated)",
    "reader restore onto the fresh stack",
    "stack healthy after restore",
    "restored database holds this run's live-check passkey",
    "restored blob",
)


class MemoryKeyring:
    """The drill's keyring: `reader up` stores the generated database password here, never in the Keychain."""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self._items.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self._items[(service, username)] = password


def throwaway(name: str) -> str:
    """The guard before every destructive step: the drill's own project, never the owner's."""
    if name == OWNER_PROJECT or not PROJECT.fullmatch(name):
        raise AssertionError(f"refusing to touch project {name!r}: not a restore-seed throwaway")
    return name


def _docker(ctx: Any, *argv: str, stdin: bytes | None = None, timeout: float = 120) -> Any:
    from reader.cli.commands import docker

    return docker(ctx, *argv, stdin=stdin, timeout=timeout)


def own_volumes(ctx: Any, name: str, keys: tuple[str, ...] | None = None) -> list[str]:
    """The project's volumes (all, or `keys`), each checked to be the project's own and labelled."""
    throwaway(name)
    project = f"label=com.docker.compose.project={name}"
    listed = _docker(ctx, "docker", "volume", "ls", "-q", "--filter", project)
    assert listed is not None
    assert listed.code == 0
    found = listed.out.decode().split()
    wanted = found if keys is None else [f"{name}_{k}" for k in keys if f"{name}_{k}" in found]
    label = f'{{{{index .Labels "{LABEL}"}}}}'
    for volume in wanted:
        assert volume.startswith(name + "_"), volume
        inspected = _docker(ctx, "docker", "volume", "inspect", "--format", label, volume)
        assert inspected is not None, volume
        assert inspected.out.decode().strip() == "drill", volume
    return wanted


def _remove_volumes(ctx: Any, name: str, keys: tuple[str, ...] | None = None) -> bool:
    volumes = own_volumes(ctx, name, keys)
    if not volumes:
        return True
    removed = _docker(ctx, "docker", "volume", "rm", *volumes)
    return removed is not None and removed.code == 0


def _psql(ctx: Any, name: str, sql: str) -> str | None:
    from reader.cli.maintenance import _psql as psql_argv

    result = _docker(ctx, *psql_argv(throwaway(name), sql))
    return result.out.decode().strip() if result is not None and result.code == 0 else None


def _blob_argv(name: str, script: str, *, read_only: bool) -> list[str]:
    from reader.cli.maintenance import _one_off

    return _one_off("reader-server:local", "10001:10001", f"{throwaway(name)}_blobs", "sh", "-c", script,
                    read_only=read_only)  # fmt: skip


def _make_ctx(tmp: Path) -> Any:
    from reader.cli.commands import Ctx
    from reader.cli.runner import PosixSpawner, SubprocessRunner, safe_env

    def no_prompt(_: str) -> str:
        raise AssertionError("the drill never prompts")

    return Ctx(
        runner=SubprocessRunner(),
        keyring=MemoryKeyring(),
        env=safe_env(os.environ),
        run_dir=tmp / "run",
        log_dir=tmp / "log",
        compose_file=tmp / "compose.yaml",
        spawner=PosixSpawner(),
        out=io.StringIO(),
        err=io.StringIO(),
        stdin=io.StringIO(),
        is_tty=False,
        getpass=no_prompt,
        ask=lambda _: False,
        sleep=time.sleep,
        monotonic=time.monotonic,
        kill=os.kill,
        ingest_spawn=None,
    )


@pytest.fixture
def drill(tmp_path: Path) -> Iterator[tuple[Any, str, Path, dict[str, Any]]]:
    """A throwaway project directory and Ctx; whatever happens, its stack, watcher and volumes are removed."""
    from reader.cli.commands import cmd_down

    ctx = _make_ctx(tmp_path)
    for image in IMAGES:
        found = _docker(ctx, "docker", "image", "inspect", "--format", "{{.Id}}", image)
        if found is None or found.code != 0:
            pytest.skip(f"the drill needs the local image {image} (built by `reader up`)")
    name = throwaway(PREFIX + secrets.token_hex(4))
    compose = COMPOSE.format(name=name, label=LABEL, never=NEVER)
    (tmp_path / "compose.yaml").write_text(compose, encoding="utf-8")
    config = tmp_path / "reader.yaml"
    config.write_text(CONFIG, encoding="utf-8")
    from reader.cli.commands import load

    assert throwaway(load(ctx, config).model.name) == name  # the rendered model names the throwaway project
    report: dict[str, Any] = {"project": name, "steps": {}}
    try:
        yield ctx, name, config, report
    finally:
        throwaway(name)
        cmd_down(ctx, config)  # the watcher of this run directory, then `docker compose -p <name> down`
        removed = _remove_volumes(ctx, name)
        project = f"label=com.docker.compose.project={name}"
        for kind in (("ps", "-aq"), ("network", "ls", "-q")):
            left = _docker(ctx, "docker", *kind, "--filter", project)
            removed = removed and left is not None and left.code == 0 and left.out.strip() == b""
        report["cleanup"] = removed
        target = os.environ.get("READER_DRILL_REPORT")
        if target:
            Path(target).write_text(json.dumps(report, indent=2), encoding="utf-8")


def test_backup_restore_drill_on_a_throwaway_project(drill: tuple[Any, str, Path, dict[str, Any]]) -> None:
    from reader.cli.commands import cmd_down, cmd_up, load, wait_healthy, watcher_running
    from reader.cli.maintenance import ROWS_SQL, SEEDED_TABLES, SYSTEM_TABLES, cmd_backup, cmd_restore

    ctx, name, config, report = drill
    steps: dict[str, bool] = report["steps"]
    backup = config.parent / "backup"

    seen = [0]  # ctx.err's length after the previous step: each failure shows only its own step's errors

    def step(label: str, ok: bool) -> None:
        steps[label] = bool(ok)
        errors, seen[0] = ctx.err.getvalue()[seen[0] :], len(ctx.err.getvalue())
        assert ok, f"{label}: {errors[-400:]}"

    assert cmd_up(ctx, config) == 0, ctx.err.getvalue()
    assert _psql(ctx, name, PASSKEY_SQL) is not None
    wrote = _docker(ctx, *_blob_argv(name, "cat > /v/drill-blob", read_only=False), stdin=BLOB)
    assert wrote is not None
    assert wrote.code == 0

    step("reader backup", cmd_backup(ctx, config, backup) == 0)
    files = [p for p in backup.iterdir() if p.is_file()]
    step("backup files are 0600", bool(files) and all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in files))
    throwaway(name)
    before = len(ctx.err.getvalue())
    refused = cmd_restore(ctx, config, backup) == 1 and "database_not_empty" in ctx.err.getvalue()[before:]
    unchanged = _psql(ctx, name, PASSKEY_COUNT_SQL) == "1" and wait_healthy(ctx, load(ctx, config).model)
    step("restore refuses a stack holding data", refused and unchanged)

    throwaway(name)
    fresh = cmd_down(ctx, config) == 0 and _remove_volumes(ctx, name, ("pgdata", "blobs"))
    fresh = fresh and cmd_up(ctx, config) == 0
    rows = _psql(ctx, name, TABLE_ROWS_SQL) or ""
    held = {t: int(c) for t, _, c in (line.partition("|") for line in rows.splitlines()) if int(c) > 0}
    report["fresh_stack_rows"] = held  # the measurement behind SYSTEM_TABLES (table names and counts only)
    unexpected = sorted(set(held) - {*SYSTEM_TABLES, *SEEDED_TABLES})
    report["fresh_stack_unclassified"] = unexpected
    step("fresh stack (volumes recreated)", fresh and _psql(ctx, name, ROWS_SQL) == "0" and not unexpected)

    throwaway(name)
    step("reader restore onto the fresh stack", cmd_restore(ctx, config, backup) == 0)
    step("stack healthy after restore", wait_healthy(ctx, load(ctx, config).model) and watcher_running(ctx))
    step("restored database holds this run's live-check passkey", _psql(ctx, name, PASSKEY_COUNT_SQL) == "1")
    read = _docker(ctx, *_blob_argv(name, "cat /v/drill-blob", read_only=True))
    step("restored blob", read is not None and read.code == 0 and read.out == BLOB)
    assert list(steps) == list(LABELS)

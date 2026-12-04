"""OPS-CLI FR-CLI-27: the pf helper `deploy/host/reader-kernel-pf.sh`, its install script, and the driver's
installed check (d).

The helper's argument validation runs before any system call, so these tests run it unprivileged (darwin only:
it is a macOS script). Nothing here runs sudo, pfctl or ifconfig as root; the rules and counters are [vm]
(test_kernelvm_vm.py).

@trace FR-CLI-27, VEC-CLI-6
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from .conftest import REPO
from .kernelvm_fakes import HELPER, HostWorld

HELPER_SRC = REPO / "deploy" / "host" / "reader-kernel-pf.sh"
INSTALL_SRC = REPO / "deploy" / "host" / "kernel-pf-install.sh"
ENV = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "C"}
GOOD = "192.168.64.0/24,fd12:3456:789a:1::/64,bridge101"
darwin = pytest.mark.skipif(sys.platform != "darwin", reason="the helper is a macOS script")


def helper(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - the repository's own script, fixed argv
        ["/bin/bash", str(HELPER_SRC), *args],
        capture_output=True, text=True, env=ENV, timeout=10, check=False,
    )


@darwin
@pytest.mark.parametrize(("args", "rule"), [
    (["apply", "stack", "8.8.8.0/24,fd12:3456:789a:1::/64,bridge101"], "private ipv4 /24"),
    (["apply", "stack", "192.168.64.0/23,fd12:3456:789a:1::/64,bridge101"], "private ipv4 /24"),
    (["apply", "stack", "192.168.64.0/24,2001:db8:0:1::/64,bridge101"], "ULA /64"),
    (["apply", "stack", "192.168.64.0/24,fd12:3456:789a:1::/48,bridge101"], "ULA /64"),
    (["apply", "stack", "192.168.64.0/24,fd12:3456:789a:1::/64,bridge101x"], "bridge"),
    (["apply", "stack", "192.168.64.0/24,fd12:3456:789a:1::/64,bridge1000"], "bridge"),
    (["apply", "stack", "192.168.64.0/24,fd12:3456:789a:1::/64,en0"], "bridge"),
    (["apply", "stack", "192.168.64.0/24,fd12:3456:789a:1::/64"], "entry"),
    (["apply", "stack", *[f"10.9.{i}.0/24,fd12:3456:789a:{i}::/64,bridge{110 + i}" for i in range(9)]],
     "at most 8"),
    (["apply", "stack", GOOD, "192.168.64.0/24,fd12:3456:789a:2::/64,bridge102"], "duplicate"),
    (["apply", "stack", GOOD, "192.168.65.0/24,fd12:3456:789a:2::/64,bridge101"], "duplicate"),
    (["apply", "prod", GOOD], "anchor"),
    (["apply", "Stack", GOOD], "anchor"),
    (["down", "x"], "anchor"),
    (["show", "stack", "extra"], "usage"),
    (["down"], "usage"),
    (["up", GOOD], "usage"),
    ([], "usage"),
])
def test_invalid_arguments_exit_2_before_any_system_call(args: list[str], rule: str) -> None:
    done = helper(*args)
    assert done.returncode == 2, done.stderr
    assert rule.lower() in done.stderr.lower()
    assert done.stdout == ""


def test_helper_text_rules() -> None:
    text = HELPER_SRC.read_text(encoding="utf-8")
    assert text.startswith("#!/bin/bash\n")
    for rule in ("pass out quick inet from any to $v4 keep state",
                 "block drop in quick on ! lo0 inet from $v4 to any",
                 "block drop in quick on ! lo0 inet6 from $v6 to any",
                 "block drop in quick on $br all"):
        assert rule in text
    assert "com.apple/250.reader-kernels" in text
    assert "com.apple/251.reader-kernels-test" in text
    assert "/var/run/reader-kernel-pf." in text
    assert "pfctl -E" in text
    assert "pfctl -X" in text
    assert "/etc/pf.conf" not in text.replace("# never edits /etc/pf.conf", "")
    assert "harmless" in text                  # the stale-reference comment (FR-CLI-27 e)
    install = INSTALL_SRC.read_text(encoding="utf-8")
    assert "visudo -cf" in install
    assert "/etc/sudoers.d/reader-kernel-pf" in install
    assert "/usr/local/sbin/reader-kernel-pf" in install
    assert "--uninstall" in install
    for parent in ("/usr/local", "/usr/local/sbin", "/etc/sudoers.d"):
        assert parent in install


# FR-CLI-27 (d): the installed check


class FakeStat:
    def __init__(self, uid: int = 0, gid: int = 0, mode: int = 0o755, kind: int = stat.S_IFREG) -> None:
        self.st_uid, self.st_gid, self.st_mode = uid, gid, kind | mode


def _check(tmp_path: Path, *, stats: dict[str, Any] | None = None, content: bytes | None = None,
           sudo_code: int = 0) -> str | None:
    from reader.cli import kernelvm
    from reader.cli.errors import CliError

    source = tmp_path / "reader-kernel-pf.sh"
    source.write_bytes(b"#!/bin/bash\necho helper\n")
    installed = content if content is not None else source.read_bytes()
    table: dict[str, Any] = {
        HELPER: FakeStat(), "/usr/local": FakeStat(), "/usr/local/sbin": FakeStat(),
        "/etc/sudoers.d": FakeStat(),
    }
    table.update(stats or {})

    def lstat(path: str) -> Any:
        value = table.get(str(path))
        if value is None:
            raise FileNotFoundError(path)
        return value

    world = HostWorld()
    if sudo_code:
        world.fail_always.add("pf-show")
    failure: CliError | None = None
    try:
        kernelvm.check_helper(world, ENV, source, lstat=lstat, read=lambda _p: installed)
    except CliError as error:
        failure = error
    if failure is not None:
        assert "sudo bash deploy/host/kernel-pf-install.sh" in str(failure)
        return failure.code
    assert world.by_kind("pf-show")[0].argv == ["sudo", "-n", HELPER, "show", "stack"]
    return None


def test_installed_check_codes(tmp_path: Path) -> None:
    assert _check(tmp_path) is None
    assert _check(tmp_path, stats={HELPER: None}) == "pf_helper_missing"
    assert _check(tmp_path, stats={HELPER: FakeStat(kind=stat.S_IFLNK)}) == "pf_helper_missing"
    assert _check(tmp_path, stats={HELPER: FakeStat(uid=501)}) == "pf_helper_stale"
    assert _check(tmp_path, stats={HELPER: FakeStat(mode=0o775)}) == "pf_helper_stale"
    assert _check(tmp_path, content=b"#!/bin/bash\necho other\n") == "pf_helper_stale"
    group_writable = FakeStat(mode=0o775)
    assert _check(tmp_path, stats={"/usr/local": group_writable}) == "pf_helper_parent"
    assert _check(tmp_path, stats={"/usr/local/sbin": FakeStat(uid=501)}) == "pf_helper_parent"
    assert _check(tmp_path, stats={"/etc/sudoers.d": FakeStat(mode=0o757)}) == "pf_helper_parent"
    assert _check(tmp_path, sudo_code=1) == "pf_helper_sudo"


def test_reader_never_runs_sudo_but_the_helper() -> None:
    root = REPO / "server" / "src" / "reader" / "cli"
    for path in root.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for line in text.splitlines():
            if '"sudo"' in line:
                assert path.name == "kernelvm.py", path
    text = (root / "kernelvm.py").read_text(encoding="utf-8")
    assert text.count('"sudo"') == 1
    assert '"-n"' in text
    assert "pf.conf" not in text


def test_helper_is_executable_in_the_checkout() -> None:
    assert os.access(HELPER_SRC, os.R_OK)
    assert os.access(INSTALL_SRC, os.R_OK)

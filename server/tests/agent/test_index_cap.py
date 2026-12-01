# @trace FR-AGENT-25, FR-AGENT-19
"""[unit] The `index` line's per-pack cap read from reader.yaml (SRV-AGENT FR-AGENT-25; SRV-CONFIG FR-CONFIG-29)."""

from __future__ import annotations

import textwrap
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from .conftest import need

BASE = """\
version: 1
instance: { url: "https://localhost", data_dir: ./data }
users: [{ handle: ivan, role: owner }]
tasks:
  ingest.context_prefix: { model: haiku }
"""
CAP = "budgets: { monthly_usd: 200, index_usd_per_pack: 5.75 }\n"


def _config(tmp: Path, budgets: str = "") -> Any:
    from reader.config import load_config

    path = tmp / "reader.yaml"
    path.write_text(textwrap.dedent(BASE) + budgets, encoding="utf-8")
    return load_config(path)


def test_line_caps_reads_the_index_cap(tmp_path: Path) -> None:
    judges = need("reader.agent.judges")
    none = judges.line_caps(_config(tmp_path))
    assert none["index_usd_per_pack"] is None and none["index_usd_per_pair_run"] is None
    caps = judges.line_caps(_config(tmp_path, CAP))
    assert caps["index_usd_per_pack"] == Decimal("5.75")
    assert caps["index_usd_per_pair_run"] is None


def test_provider_line_cap_for_the_prefix_task(tmp_path: Path) -> None:
    provider = need("reader.agent.provider")
    errors = need("reader.agent.errors")
    with_cap = provider.AgentProvider(None, _config(tmp_path, CAP), object())
    assert with_cap._line_cap("ingest.context_prefix", "index") == (Decimal("5.75"), "index_budget_exhausted")
    without = provider.AgentProvider(None, _config(tmp_path), object())
    with pytest.raises(errors.AgentError) as refused:
        without._line_cap("ingest.context_prefix", "index")
    assert refused.value.code == "cap_missing"

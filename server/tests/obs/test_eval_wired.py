"""SRV-OBS FR-OBS-44 [unit]: the pinned brain-eval-v1 set (generated, byte-equal, pinned in both phase2.yaml
copies), the eval cap read from reader.yaml, and the wired ports: find on the owner channel at the profile's
budget with no judge, and one eval-line Provider call per judge under the run's scope id.

@trace FR-OBS-44
"""

from __future__ import annotations

import hashlib
import importlib.util
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from ruamel.yaml import YAML

from .conftest import require

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "spec" / "fixtures"
PINNED = FIXTURES / "SRV-OBS" / "brain-eval-v1.yaml"
SOURCE = FIXTURES / "eval" / "pilot-eval-v1.yaml"
KEYS = {"id", "question_type", "chapter", "question", "gold_pages", "expected_facts"}
OWNER = uuid.UUID("00000000-0000-4000-8000-000000000001")
CONFIG = """\
version: 1
instance: { url: "https://localhost", data_dir: ./data }
users:
  - handle: ivan
    role: owner
    providers:
      - { kind: anthropic-subscription, token: "secret://keychain/reader-ai/claude-oauth-token" }
tasks:
  judge.eval.sufficiency: { model: sonnet }
budgets: { monthly_usd: 200, eval_usd_per_run: 1.50 }
"""


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _compose() -> ModuleType:
    spec = importlib.util.spec_from_file_location("compose_eval", FIXTURES / "SRV-OBS" / "compose_eval.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _expand(entries: Sequence[str]) -> list[int]:
    out: list[int] = []
    for entry in entries:
        first, _, last = entry.partition("-")
        out += [p for p in range(int(first), int(last or first) + 1) if p not in out]
    return out


def test_the_pinned_file_is_the_generator_output() -> None:
    assert _compose().render(SOURCE.read_bytes()) == PINNED.read_text(encoding="utf-8")


def test_the_pinned_records() -> None:
    yaml = YAML(typ="safe")
    pinned = yaml.load(PINNED.read_text(encoding="utf-8"))
    source = yaml.load(SOURCE.read_text(encoding="utf-8"))
    records, origin = pinned["questions"], source["questions"]
    assert [r["id"] for r in records] == [q["id"] for q in origin] and len(records) == 90
    types = {"exact": "exact", "thematic": "thematic", "fact-check": "fact_check"}
    for record, q in zip(records, origin, strict=True):
        assert set(record) == KEYS
        assert record["question_type"] == types[q["type"]]
        assert (record["chapter"], record["question"], record["expected_facts"]) == (
            q["chapter"], q["question"], q["expected_facts"])
        assert record["gold_pages"] == _expand(q["gold_pages"])
        assert 1 <= len(record["gold_pages"]) <= 20 and all(1 <= p <= 2000 for p in record["gold_pages"])
    assert {t: sum(r["question_type"] == t for r in records) for t in types.values()} == {
        "exact": 30, "thematic": 30, "fact_check": 30}
    ranged = next(r for r, q in zip(records, origin, strict=True) if q["gold_pages"] == ["33-35"])
    assert ranged["gold_pages"] == [33, 34, 35]
    assert pinned["source_sha256"] == source["source_sha256"]


def test_the_pin_in_both_copies_and_start_accepts_the_file() -> None:
    ev = require("reader.obs.eval")
    text = PINNED.read_text(encoding="utf-8")
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    yaml = YAML(typ="safe")
    for copy in (FIXTURES / "SRV-OBS" / "phase2.yaml", REPO / "server" / "src" / "reader" / "obs" / "phase2.yaml"):
        assert yaml.load(copy.read_text(encoding="utf-8"))["eval_sets"]["brain-eval-v1"]["sha256"] == sha
    name, records = ev.check_start("mcp", ("judge.eval.sufficiency",), set_text=text, cap_usd=Decimal("1.50"),
                                   floors={"judge.eval.sufficiency": Decimal("0.002")})
    assert (name, len(records)) == ("brain-eval-v1", 90)
    assert len(ev.dataset_records({"questions": records})) == 90


def test_another_source_writes_nothing(tmp_path: Path) -> None:
    source, out = tmp_path / "set.yaml", tmp_path / "out.yaml"
    source.write_bytes(SOURCE.read_bytes() + b"\n")
    assert _compose().main([str(source), str(out)]) == 2
    assert not out.exists()


def test_eval_budget_reads_reader_yaml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ev = require("reader.obs.eval")
    assert ev.BUDGET is None
    path = tmp_path / "reader.yaml"
    monkeypatch.setenv("READER_CONFIG", str(path))
    assert ev.eval_budget() == (None, {})  # no file: start refuses cap_missing
    path.write_text(CONFIG, encoding="utf-8")
    cap, floors = ev.eval_budget()
    assert cap == Decimal("1.50")
    assert dict(floors) == {s: Decimal("0.002") for s in ev.EVAL_SLOTS}
    path.write_text(CONFIG.replace(", eval_usd_per_run: 1.50", ""), encoding="utf-8")
    assert ev.eval_budget()[0] is None
    with pytest.raises(ev.StartRefused) as refused:
        ev.check_start("mcp", ("judge.eval.sufficiency",), set_text=PINNED.read_text(encoding="utf-8"),
                       cap_usd=ev.eval_budget()[0], floors=ev.eval_budget()[1])
    assert refused.value.code == "cap_missing"


class Result:
    def __init__(self, row: Any) -> None:
        self.row = row

    def first(self) -> Any:
        return self.row


class Conn:
    def __init__(self) -> None:
        self.params: list[Mapping[str, Any]] = []

    async def execute(self, _sql: Any, params: Mapping[str, Any]) -> Result:
        self.params.append(params)
        return Result(SimpleNamespace(handle="ivan", role="owner") if params.get("o") == OWNER else None)


class Engine:
    def __init__(self) -> None:
        self.conn = Conn()

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[Conn]:
        yield self.conn


def _card(cid: str, judged: bool) -> dict[str, Any]:
    return {"id": cid, "layer": "L1", "title": "t", "text": f"text of {cid}", "cite": [], "next": [],
            "source": {"id": "s", "role": None, "as_of": None, "reliability": None, "license": "personal-use"},
            "judged": judged}


@pytest.mark.anyio
async def test_wired_find(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ev = require("reader.obs.eval")
    find_mod = require("reader.search.find")
    policy_mod = require("reader.search.policy")
    path = tmp_path / "reader.yaml"
    path.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("READER_CONFIG", str(path))
    seen: dict[str, Any] = {}
    skip_reason = ["gate"]

    class Corpus:
        async def candidates(self, *args: Any) -> Any:
            return SimpleNamespace(cards=[SimpleNamespace(id="spn:a", pack_id="p2"),
                                          SimpleNamespace(id="spn:b", pack_id="p1"),
                                          SimpleNamespace(id="spn:x", pack_id="p9")])

        async def neighbours(self, *args: Any) -> Mapping[str, Any]:
            return {}

    async def fake_find(caller: Any, channel: str, query: str, *, deps: Any, budget: int, **kw: Any) -> Any:
        seen.update(caller=caller, channel=channel, query=query, deps=deps, budget=budget, kw=kw)
        await deps.corpus.candidates(caller, channel, None, query, {}, ())
        return {"brain_version": "b", "policy_version": "v", "budget": budget,
                "cards": [_card("spn:a", True), _card("spn:b", False)], "judge_ran": False, "judge_skip": skip_reason[0],
                "degraded": False}

    monkeypatch.setattr(find_mod, "find", fake_find)

    class Ported(ev.Wired):  # type: ignore[misc, name-defined]
        def corpus(self, conn: Any, policy: Any) -> Any:
            return Corpus()

    budgets = {p: policy_mod.current()[0].channel(p)["budget_default"] for p in ("mcp", "tutor")}
    assert budgets == {"mcp": 4000, "tutor": 21000}  # ADR-0040 stage 1 (SRV-SEARCH kl_mcp_budget)
    for profile in ("mcp", "tutor"):
        got = await Ported().find(Conn(), OWNER, "Q?", profile)
        assert (seen["channel"], seen["query"], seen["budget"], seen["kw"]) == ("owner", "Q?", budgets[profile], {})
        assert (seen["caller"].user_id, seen["caller"].roles, seen["caller"].provider) == (OWNER, ("owner",), True)
        assert seen["deps"].judge is None
        assert got.card_ids == ["spn:a", "spn:b"] and got.pack_ids == ["p1", "p2"]
        assert got.views == [("spn:a", "text of spn:a"), ("spn:b", "text of spn:b")]
        assert (got.judge_ran, got.judge_skip, got.gate) == (False, "gate", "separated")
        assert got.judged_tokens > 0 and got.unjudged_tokens > 0
        assert got.tokens > got.judged_tokens + got.unjudged_tokens and got.find_ms >= 0
    skip_reason[0] = "error"
    path.write_text(CONFIG.replace("    providers:\n      - { kind: anthropic-subscription, token: "
                                   "\"secret://keychain/reader-ai/claude-oauth-token\" }\n", ""), encoding="utf-8")
    got = await Ported().find(Conn(), OWNER, "Q?", "mcp")
    assert got.gate == "not_separated" and seen["caller"].provider is False
    with pytest.raises(ev.NotWired):
        await Ported().cards(Conn(), OWNER, ["spn:a"])
    with pytest.raises(ev.NotWired):
        await Ported().find(Conn(), uuid.uuid4(), "Q?", "mcp")  # no users row: the record fails


@pytest.mark.anyio
async def test_wired_judge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ev = require("reader.obs.eval")
    judges = require("reader.agent.judges")
    errors = require("reader.agent.errors")
    path = tmp_path / "reader.yaml"
    path.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("READER_CONFIG", str(path))
    calls: list[Any] = []
    refuse: list[str] = []

    class Provider:
        async def run(self, call: Any) -> Any:
            if refuse:
                raise errors.agent_error(refuse[0])
            calls.append(call)
            return SimpleNamespace(text='{"score": 0.5}')

    class Ported(ev.Wired):  # type: ignore[misc, name-defined]
        @asynccontextmanager
        async def provider(self, engine: Any) -> AsyncIterator[Any]:
            yield Provider()

    eval_id = uuid.uuid4()
    ev.ENGINE.set(Engine())
    assert await Ported().judge("judge.eval.sufficiency", "SYS", "DATA", eval_id, OWNER) == '{"score": 0.5}'
    (call,) = calls
    assert (call.owner_id, call.handle, call.run_id) == (OWNER, "ivan", judges.scope_run_id(OWNER, "eval_run",
                                                                                            str(eval_id)))
    assert (call.task, call.stage, call.attempt, call.line, call.lesson_id) == (
        "judge.eval.sufficiency", "judge.eval.sufficiency", 1, None, None)
    assert (call.system, call.prompt, call.max_output_tokens, call.floor_usd, call.run_cap_usd) == (
        "SYS", "DATA", 256, Decimal("0.002"), Decimal("1.50"))
    assert (call.thinking_off, call.abort_on_retry, call.deadline_s) == (True, True, 60.0)
    assert Ported().model("judge.eval.sufficiency") == "claude-sonnet-5-5"
    refuse.append("eval_budget_exhausted")
    with pytest.raises(ev.EvalCapReached):
        await Ported().judge("judge.eval.sufficiency", "SYS", "DATA", eval_id, OWNER)
    refuse[0] = "cap_missing"
    with pytest.raises(errors.AgentError):
        await Ported().judge("judge.eval.sufficiency", "SYS", "DATA", eval_id, OWNER)
    assert Ported().versions()[0] is None and Ported().versions()[2] is None
    refuse.clear()
    path.write_text(CONFIG.replace(", eval_usd_per_run: 1.50", ""), encoding="utf-8")
    with pytest.raises(ev.NotWired):  # no cap: no Provider call at all
        await Ported().judge("judge.eval.sufficiency", "SYS", "DATA", eval_id, OWNER)
    assert len(calls) == 1

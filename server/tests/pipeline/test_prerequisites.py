# @trace FR-PIPELINE-32, FR-PIPELINE-33, INV-PIPELINE-7, VEC-PIPELINE-8, FR-PIPELINE-13
"""The `prerequisites` stage's pure steps over VEC-PIPELINE-8 (parse, the registry pass, the G1-order report and
the concept batch), the INV-PIPELINE-7 property, and FR-PIPELINE-13's reserve arithmetic at the 64,000-token draft
(SRV-PIPELINE graded_revision). [unit]"""

from __future__ import annotations

import json
import math
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from .conftest import FIXTURES, MATERIAL, load_yaml, need

VECTORS = load_yaml(FIXTURES / "prerequisites.yaml")
OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-5"


def _span(alias_or_id: str | None) -> str | None:
    return None if alias_or_id is None else alias_or_id.replace("S:", f"{MATERIAL}:")


def _aliases() -> dict[str, Any]:
    source = need("reader.pipeline.source")
    return {f"s{k}": source.Span(f"{MATERIAL}:{k}", 61, "text", f"t{k}") for k in (1, 2, 3)}


def _registry() -> Any:
    registry = need("reader.kb.registry")
    batches = [
        registry.Batch(
            b["version"],
            tuple(tuple(c) for c in b.get("concepts", [])),
            tuple(tuple(a) for a in b.get("aliases", [])),
            tuple(tuple(e) for e in b.get("edges", [])),
        )
        for b in VECTORS["registry"]
    ]
    return registry.view(batches)


def _later(case: dict[str, Any]) -> list[Any]:
    pre = need("reader.pipeline.prerequisites")
    return [pre.Later(x["lesson"], x["ordinal"], tuple(x["teaches"])) for x in case.get("later", [])]


def _output(case: dict[str, Any]) -> Any:
    if "edges_count" in case:
        return {"edges": [{"from": case["teaches"][0], "to": "con:hash"}] * case["edges_count"]}
    out = case["output"]
    return json.loads(out) if isinstance(out, str) else out


def _run(case: dict[str, Any]) -> tuple[Any, Any, Any]:
    pre = need("reader.pipeline.prerequisites")
    registry = _registry()
    teaches = tuple(case["teaches"])
    parsed = pre.parse(_output(case), teaches, _aliases())
    settled = pre.settle(parsed.edges, registry, teaches, _later(case))
    items = tuple(case.get("recall", ()))
    proposal = pre.proposal(settled, registry, teaches, items)
    return parsed, settled, proposal


@pytest.mark.parametrize("case", [c for c in VECTORS["cases"] if "generate" not in c], ids=lambda c: c["name"])
def test_prerequisites_vectors(case: dict[str, Any]) -> None:
    expect = case["expect"]
    if expect.get("invalid_output"):
        from reader.agent.errors import AgentError

        with pytest.raises(AgentError) as refused:
            _run(case)
        assert refused.value.code == "output_invalid"
        return
    parsed, settled, proposal = _run(case)
    assert parsed.invalid == expect["invalid"]
    if "kept_count" in expect:
        assert (len(settled.kept), len(settled.dropped)) == (expect["kept_count"], expect["dropped_count"])
        return
    assert [[e.from_, e.to, e.source] for e in settled.kept] == [
        [a, b, _span(s)] for a, b, s in expect["kept"]
    ]
    assert [list(d) for d in settled.dropped] == expect["dropped"]
    assert [list(c) for c in settled.order_conflicts] == expect["order_conflicts"]
    if expect["batch"] is None:
        assert proposal is None
        return
    assert [list(c) for c in proposal.concepts] == expect["batch"]["concepts"]
    assert [[a, b, s] for a, b, s in proposal.edges] == [[a, b, _span(s)] for a, b, s in expect["batch"]["edges"]]
    assert list(proposal.unproposed) == expect["batch"]["unproposed"]


def test_a_batch_over_the_bound_leaves_out_recall_only_concepts() -> None:
    pre = need("reader.pipeline.prerequisites")
    kb_store = need("reader.kb.store")
    case = next(c for c in VECTORS["cases"] if "generate" in c)
    g, expect = case["generate"], case["expect"]
    teaches = tuple(f"con:c{i:02d}" for i in range(1, g["teaches"] + 1))
    edges = [
        {"from": c, "to": f"{c}-t{j}"} for c in teaches for j in range(1, g["targets_per_concept"] + 1)
    ]
    recall = tuple(f"con:r{i:03d}" for i in range(1, g["recall_only"] + 1))
    registry = _registry()
    parsed = pre.parse({"edges": edges}, teaches, _aliases())
    settled = pre.settle(parsed.edges, registry, teaches, [])
    proposal = pre.proposal(settled, registry, teaches, recall)
    assert len(proposal.concepts) == expect["batch_concepts"]
    assert len(proposal.edges) == expect["batch_edges"]
    assert list(proposal.unproposed) == list(recall[-expect["unproposed_last_recall"] :])
    assert len(proposal.concepts) + len(proposal.edges) == kb_store.BATCH_ITEMS


def test_labels_are_made_from_ids() -> None:
    pre = need("reader.pipeline.prerequisites")
    assert pre.label("con:double-spend") == "double spend"
    assert pre.label("con:bip-32") == "bip 32"
    assert pre.PER_CONCEPT == 5


# --- INV-PIPELINE-7: the property ----------------------------------------------------------------------------------

IDS = st.sampled_from([f"con:{x}" for x in ("a", "b", "c", "d", "e", "f", "g", "h")])


@st.composite
def _world(draw: Any) -> tuple[Any, tuple[str, ...], list[Any], tuple[str, ...]]:
    registry = need("reader.kb.registry")
    known = draw(st.lists(IDS, unique=True, max_size=6))
    edges = draw(st.lists(st.tuples(IDS, IDS), max_size=8))
    merges = draw(st.lists(st.tuples(IDS, IDS), max_size=2))
    batches = [
        registry.Batch(1, tuple((c, c[4:]) for c in known), (), ()),
        registry.Batch(2, (), tuple(merges), ()),
        registry.Batch(3, (), (), tuple(edges)),
    ]
    reg = registry.view(batches)
    teaches = tuple(draw(st.lists(IDS, unique=True, min_size=1, max_size=4)))
    junk = st.one_of(st.just("x"), st.just({"from": "con:zz", "to": "con:a"}), st.just({"from": teaches[0]}),
                     st.just({"from": teaches[0], "to": "Not An Id"}))
    good = st.builds(lambda a, b: {"from": a, "to": b}, st.sampled_from(teaches), IDS)
    raw = draw(st.lists(st.one_of(good, good, junk), max_size=25))
    recall = tuple(draw(st.lists(IDS, max_size=3)))
    return reg, teaches, raw, recall


@settings(max_examples=300, deadline=None)
@given(_world())
def test_kept_edges_stay_a_dag_and_every_candidate_is_accounted_for(world: Any) -> None:
    pre = need("reader.pipeline.prerequisites")
    registry = need("reader.kb.registry")
    reg, teaches, raw, recall = world
    parsed = pre.parse({"edges": raw}, teaches, _aliases())
    settled = pre.settle(parsed.edges, reg, teaches, [])
    assert len(settled.kept) + len(settled.dropped) + parsed.invalid == len(raw)
    pairs = [(e.from_, e.to) for e in settled.kept]
    assert all(a != b for a, b in pairs) and len(set(pairs)) == len(pairs)
    _, cyclic = registry.acyclic((), [*sorted(reg.requires), *pairs])
    assert cyclic == ()
    proposal = pre.proposal(settled, reg, teaches, recall)
    if proposal is None:
        return
    ids = [c for c, _ in proposal.concepts]
    # SRV-KB FR-KB-5's conditions, stated (reader.kb.store._valid is private)
    assert all(registry.is_concept_id(c) and 0 < len(label) <= 200 for c, label in proposal.concepts)
    assert all(a in ids or a in reg.canonical for a, _, _ in proposal.edges)
    assert all(b in ids or b in reg.canonical for _, b, _ in proposal.edges)
    assert len(set(ids)) == len(ids)
    assert len({(a, b) for a, b, _ in proposal.edges}) == len(proposal.edges)
    assert 0 < len(proposal.concepts) + len(proposal.edges) <= 200
    assert not ({(a, b) for a, b, _ in proposal.edges} & reg.requires)


# --- FR-PIPELINE-13: the reserve arithmetic at the 64,000-token draft ----------------------------------------------

SOURCE_CHARS, NOTEBOOK_CHARS, REPORT_CHARS, CLAIMS_CHARS, DRAFT_USER_CHARS = 66_385, 52_000, 13_000, 4_000, 100
SETTLED = {"draft": Decimal("0.714492"), "revise": Decimal("0.896372")}  # RESULT.md re-measure run 1
FIRST_PASS_FAILING_AT_REVIEW = Decimal("0.714492") + Decimal("0.275056") + Decimal("0.419216")
LOOP = Decimal("1.481304")


def _cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _reserves(revise_cap: int | None = None) -> dict[str, Decimal]:
    ledger = need("reader.agent.ledger")
    prompts = need("reader.pipeline.prompts")
    stages = need("reader.pipeline.stages").load()
    p = prompts.load()

    def system(stage: str) -> int:
        return SOURCE_CHARS + 2 + len(prompts.PREAMBLE) + 2 + len(p.text(stage))

    extra = {
        "draft": DRAFT_USER_CHARS, "revise": NOTEBOOK_CHARS + REPORT_CHARS, "prerequisites": NOTEBOOK_CHARS,
        "fact_check": NOTEBOOK_CHARS + CLAIMS_CHARS, "adversarial_review": NOTEBOOK_CHARS,
    }
    model = {"fact_check": SONNET}
    out: dict[str, Decimal] = {}
    for stage, chars in extra.items():
        cap = stages.stages[stage].max_output_tokens
        if stage == "revise" and revise_cap is not None:
            cap = revise_cap
        out[stage] = ledger.worst_case(model.get(stage, OPUS), system(stage) + chars, cap, custom_system=True)
    return out


def test_the_reserves_at_l02_match_the_spec() -> None:
    r = _reserves()
    assert {k: _cents(v) for k, v in r.items()} == {
        "draft": Decimal("1.57"), "revise": Decimal("1.83"), "prerequisites": Decimal("0.81"),
        "fact_check": Decimal("0.41"), "adversarial_review": Decimal("0.81"),
    }
    assert _cents(_reserves(32_000)["revise"]) == Decimal("1.19")  # the former cap
    five = r["draft"] + 3 * r["revise"] + r["prerequisites"]
    assert _cents(five) == Decimal("7.85") and five <= Decimal("8.00")
    assert math.isclose(float(r["draft"]), 1.569, abs_tol=0.0015)


def _loops_admitted(budget: Decimal) -> tuple[int, Decimal]:
    """The draft task under the loop rule: each loop plans revise + prerequisites (FR-PIPELINE-23 revised)."""
    r = _reserves()
    plan = r["revise"] + r["prerequisites"]
    spent, loops = SETTLED["draft"], 0
    for _ in range(3):
        if spent + plan > budget:
            break
        loops += 1
        spent += SETTLED["revise"]
    return loops, spent


def test_a_four_dollar_draft_task_refuses_the_second_loop_and_eight_admits_all() -> None:
    assert _loops_admitted(Decimal("4.00"))[0] == 1
    loops, spent = _loops_admitted(Decimal("8.00"))
    assert loops == 3
    assert spent + _reserves()["prerequisites"] <= Decimal("8.00")  # the prerequisites call after loop 3


@pytest.mark.parametrize(("revise_cap", "total", "admitted"), [(None, "8.22", False), (32_000, "7.58", True)])
def test_the_run_cap_on_the_third_loop(revise_cap: int | None, total: str, admitted: bool) -> None:
    """At the shipped 64,000 revise cap the measured sequence gets loop 2 and is refused loop 3."""
    r = _reserves(revise_cap)
    plan = r["revise"] + r["fact_check"] + r["adversarial_review"] + r["prerequisites"]
    assert FIRST_PASS_FAILING_AT_REVIEW + LOOP + plan <= Decimal("8.00")  # loop 2
    before_loop_3 = FIRST_PASS_FAILING_AT_REVIEW + 2 * LOOP
    assert (before_loop_3 + plan <= Decimal("8.00")) is admitted
    assert _cents(before_loop_3 + plan) == Decimal(total)

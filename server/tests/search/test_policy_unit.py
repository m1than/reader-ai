"""SRV-SEARCH [unit]: the retrieval policy as data, its schema, declared() and the route table.

@trace FR-SEARCH-34
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import time
from pathlib import Path
from typing import Any

import pytest

from .conftest import CONFIG, MAT_EN, MAT_RU, need

CHANNELS = ("mcp", "owner", "tutor", "pipeline")
TYPES = ("exact", "thematic", "current_state", "fact_check")
SLOTS = {"judge.find": "claude-haiku-4-5"}
MODELS = ["BAAI/bge-m3@r1"]


def _policy() -> Any:
    return need("reader.search.policy")


def _shipped() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(_policy().POLICY_FILE.read_text(encoding="utf-8"))
    return data


def _load(tmp_path: Path, data: dict[str, Any]) -> Any:
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return _policy().load(path)


def _refused(tmp_path: Path, data: dict[str, Any]) -> None:
    with pytest.raises(_policy().PolicyError) as caught:
        _load(tmp_path, data)
    assert caught.value.code == "policy_invalid"


def _expected_route(channel: str, kind: str) -> dict[str, Any]:
    """proposed_bounds routes_initial: L1 everywhere, every filter null, newest_as_of false, rrf false;
    the tutor routes carry l5_boost true (inert)."""
    route: dict[str, Any] = {
        "layers": ["L1", "L4"]
        if channel == "mcp"
        else ["L1"],  # paired SRV-MCP / SRV-KB change (routes_initial)
        "filters": {"role": None, "form": None, "reliability_min": None, "newest_as_of": False},
        "rrf": False,
    }
    if channel == "tutor":
        route["l5_boost"] = True
    return route


def test_shipped_policy_validates_and_carries_the_initial_values() -> None:
    policy = _policy()
    loaded = policy.load()
    data = loaded.data
    assert data == _shipped()
    assert data["routes"] == {f"{c}.{t}": _expected_route(c, t) for c in CHANNELS for t in TYPES}
    assert data["channels"] == {
        "mcp": {"budget_default": 4000, "budget_max": 4000, "card_context": True},  # ADR-0040 stage 1
        "owner": {
            "budget_default": 2000,
            "budget_max": 21000,
            "card_context": True,
            # ADR-0040 stage 2 (kl_owner_judge_first (1)): built, gate off until the confirmation runs
            "judge_first": {"gate": {"mode": "never_judge", "margin": None}, "top_k": 10, "timeout_s": 2.0},
        },
        "tutor": {"budget_default": 21000, "budget_max": 21000, "card_context": False},
        "pipeline": {"budget_default": 150000, "budget_max": 150000, "card_context": True},
    }
    tutor = data["channels"]["tutor"]  # V.kl-tutor-find: default = maximum = the owner's maximum
    assert tutor["budget_default"] == tutor["budget_max"] == data["channels"]["owner"]["budget_max"]
    assert data["card_budgets"] == {"L0": 200, "L1": 600, "L2": {"leaf": 100, "chapter": 300, "root": 500}}
    assert data["gate"] == {"mode": "never_judge", "margin": None}
    assert data["judge"] == {"timeout_s": 2.2, "input_cap_tokens": 3000}
    assert (data["candidates_max"], data["expand_cap"], data["expand_per_card"]) == (50, 50, 2)
    assert (data["expand_decay"], data["preselect_factor"], data["same_point_tau"]) == (0.5, 1.5, None)
    assert data["objective"] == {"identifier_weight": 2, "lexeme_weight": 1, "relevance_weight": 1.0}
    assert (data["rrf_k"], data["w_dense"], data["k_max"], data["budget_min"]) == (60, 5, 50, 400)
    assert (data["open_depth_max"], data["quote_max_chars"], data["quotes_per_card_max"]) == (4, 300, 1)
    assert (data["walk_quote_fraction_max"], data["owner_judge_run_cap_usd"]) == (0.1, 0.01)
    names = ("relevance", "sufficiency", "groundedness", "self_contained", "citation_supports_claim")
    assert data["thresholds"] == {
        "judge.find.sufficiency_threshold": 0.5,
        **{f"judge.eval.{n}.pass_threshold": 0.5 for n in names},
    }


def test_judge_input_cap_equals_the_lane_bound() -> None:
    lane = need("reader.agent.lane")
    assert _shipped()["judge"]["input_cap_tokens"] == lane.JUDGE_FIND_INPUT_TOKENS_MAX


def _closed_objects(data: dict[str, Any]) -> list[dict[str, Any]]:
    route = data["routes"]["mcp.exact"]
    first = data["channels"]["owner"]["judge_first"]
    return [
        data,
        data["channels"],
        data["channels"]["mcp"],
        data["routes"],
        route,
        route["filters"],
        data["question_rules"],
        data["question_rules"]["current_state"],
        data["card_budgets"],
        data["card_budgets"]["L2"],
        data["objective"],
        data["gate"],
        data["judge"],
        data["thresholds"],
        data["channels"]["owner"],
        first,
        first["gate"],
    ]


def test_every_closed_object_refuses_an_extra_key(tmp_path: Path) -> None:
    for index in range(len(_closed_objects(_shipped()))):
        data = _shipped()
        _closed_objects(data)[index]["zz_extra"] = 1
        _refused(tmp_path, data)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("judge", "timeout_s"), 8.1),
        (("channels", "mcp", "budget_default"), 4001),  # default above max
        (("budget_min",), 4001),  # mcp's budgets below budget_min
        (("owner_judge_run_cap_usd",), 0.001),
        (("preselect_factor",), 0.9),
        (("thresholds", "judge.find.sufficiency_threshold"), 1.1),
        (("gate", "mode"), "margin"),  # margin mode without a margin
        (("routes", "mcp.exact", "filters", "role"), "bogus"),  # not a value of the facets file
        (("routes", "mcp.exact", "filters", "form"), "poetry"),
        (("routes", "mcp.exact", "layers"), ["L9"]),
        (("routes", "mcp.exact", "l5_boost"), True),  # tutor only
        (("question_rules", "identifier"), ["(a+)+$"]),  # super-linear backtracking
        (("question_rules", "identifier"), ["("]),  # not a regex
        (("channels", "owner", "judge_first", "top_k"), 0),
        (("channels", "owner", "judge_first", "top_k"), 51),
        (("channels", "owner", "judge_first", "timeout_s"), 0),
        (("channels", "owner", "judge_first", "timeout_s"), 8.1),
        (("channels", "owner", "judge_first", "gate", "mode"), "margin"),  # margin mode without a margin
        (("channels", "owner", "judge_first", "gate", "mode"), "judge_last"),
    ],
)
def test_out_of_range_values_are_refused(tmp_path: Path, path: tuple[str, ...], value: Any) -> None:
    data = _shipped()
    node = data
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    _refused(tmp_path, data)


def test_a_missing_route_is_refused(tmp_path: Path) -> None:
    data = _shipped()
    del data["routes"]["owner.thematic"]
    _refused(tmp_path, data)


def test_valid_variants_load(tmp_path: Path) -> None:
    data = _shipped()
    data["gate"] = {"mode": "margin", "margin": 0.05}
    data["routes"]["mcp.exact"]["filters"]["role"] = "map"
    data["routes"]["mcp.exact"]["filters"]["form"] = "code"
    data["routes"]["mcp.exact"]["filters"]["reliability_min"] = "B"
    assert _load(tmp_path, data).data["gate"]["margin"] == 0.05


def test_judge_first_is_per_channel_and_its_gate_ships_off(tmp_path: Path) -> None:
    """ADR-0040 stage 2 (kl_owner_judge_first (1)): owner alone carries judge_first; its gate stays
    never_judge until the confirmation runs; every other channel reads the global gate and timeout."""
    loaded = _policy().load()
    assert loaded.judge_first("owner") == {
        "gate": {"mode": "never_judge", "margin": None},
        "top_k": 10,
        "timeout_s": 2.0,
    }
    assert [c for c in CHANNELS if loaded.judge_first(c) is not None] == ["owner"]
    assert all(loaded.gate(c) == {"mode": "never_judge", "margin": None} for c in CHANNELS)
    assert (loaded.judge_timeout_s("owner"), loaded.judge_timeout_s("tutor")) == (2.0, 2.2)
    data = _shipped()
    data["gate"] = {"mode": "always_judge", "margin": None}
    data["channels"]["owner"]["judge_first"]["gate"] = {"mode": "margin", "margin": 0.05}
    data["channels"]["owner"]["judge_first"]["timeout_s"] = 1.5
    varied = _load(tmp_path, data)
    assert varied.gate("owner") == {"mode": "margin", "margin": 0.05}
    assert varied.gate("tutor") == {"mode": "always_judge", "margin": None}
    assert (varied.judge_timeout_s("owner"), varied.judge_timeout_s("pipeline")) == (1.5, 2.2)
    del data["channels"]["owner"]["judge_first"]
    plain = _load(tmp_path, data)
    assert plain.judge_first("owner") is None
    assert plain.gate("owner") == {"mode": "always_judge", "margin": None}
    assert plain.judge_timeout_s("owner") == 2.2


def test_find_routes_are_the_route_ids() -> None:
    policy = _policy()
    assert policy.find_routes() == tuple(sorted(f"{c}.{t}" for c in CHANNELS for t in TYPES))


def test_declared_has_fr_obs_21_keys_and_moves_with_each_input(tmp_path: Path) -> None:
    policy = _policy()
    versions = need("reader.obs.versions")
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "judge_find.md").write_bytes(b"judge prompt")
    facets = tmp_path / "facets.yaml"
    facets.write_bytes(need("reader.ingest.facets").FACETS_FILE.read_bytes())

    def declared(data: dict[str, Any] | None = None, **kw: Any) -> dict[str, Any]:
        loaded = _load(tmp_path, data or _shipped()) if data is not None else policy.load(facets_path=facets)
        args: dict[str, Any] = {"slots": SLOTS, "embedding_models": MODELS, "prompts_dir": prompts}
        args.update(kw)
        result: dict[str, Any] = policy.declared(loaded, **args)
        return result

    base = declared()
    assert set(base) == set(versions.POLICY_KEYS)
    assert base["routes"] == _shipped()  # the whole parsed file
    assert base["k"] == 50 and base["rrf_k"] == 60
    assert base["prompts"] == {"judge_find.md": hashlib.sha256(b"judge prompt").hexdigest()}
    assert base["slots"] == SLOTS and base["embedding_models"] == ["BAAI/bge-m3@r1"]
    assert base["facets_sha256"] == hashlib.sha256(facets.read_bytes()).hexdigest()
    version = versions.policy_version(base)
    loaded = policy.load(facets_path=facets)
    assert policy.policy_version(loaded, slots=SLOTS, embedding_models=MODELS, prompts_dir=prompts) == version
    changed = _shipped()
    changed["routes"]["mcp.exact"]["rrf"] = True
    assert versions.policy_version(declared(changed)) != version  # a route field
    changed = _shipped()
    changed["expand_decay"] = 0.4
    assert versions.policy_version(declared(changed)) != version  # any declared value
    assert versions.policy_version(declared(slots={"judge.find": "claude-sonnet-5-5"})) != version
    assert versions.policy_version(declared(embedding_models=["BAAI/bge-m3@r2"])) != version
    (prompts / "judge_find.md").write_bytes(b"judge prompt, edited")
    assert versions.policy_version(declared()) != version
    (prompts / "judge_find.md").write_bytes(b"judge prompt")
    facets.write_bytes(facets.read_bytes() + b"\n# a comment\n")
    assert versions.policy_version(declared()) != version  # the facets bytes
    facets.write_bytes(need("reader.ingest.facets").FACETS_FILE.read_bytes())
    assert versions.policy_version(declared()) == version
    assert "code_version" not in base


def test_policy_loads_once_per_process() -> None:
    policy = _policy()
    assert policy.policy() is policy.policy()


def test_question_rules_answer_adversarial_input_within_50_ms() -> None:
    import re

    rules = _shipped()["question_rules"]
    patterns = [*rules["identifier"], *(p for ps in rules["current_state"].values() for p in ps)]
    assert patterns
    inputs = [
        "BIP-" * 250,
        "OP_" * 333,
        "0x" + "f" * 998,
        "a" * 1000,
        "б" * 1000,
        "1" * 1000,
        " -_:" * 250,
        "rfc" * 333,
        ("текущ" + " ") * 166,
        "x" * 999 + "!",
    ]
    for pattern in patterns:
        compiled = re.compile(pattern)
        for text in inputs:
            assert len(text) <= 1000
            start = time.perf_counter()
            compiled.search(text)
            assert time.perf_counter() - start <= 0.05, pattern


def test_canonical_json_and_the_estimator() -> None:
    policy = _policy()
    assert policy.canonical({"b": "ключ", "a": [1, 2]}) == '{"a":[1,2],"b":"ключ"}'.encode()
    for text in ("", "a", "ab", "abc", "ключ" * 5):
        assert policy.estimate(text) == math.ceil(len(text) / 2.0)


def test_shipped_policy_copy_is_independent() -> None:
    data = _shipped()
    other = copy.deepcopy(data)
    other["k_max"] = 1
    assert _policy().load().data["k_max"] == 50


# ---- phase 2 unit 5: the structural regex check, bind() and the start of api and worker ----


@pytest.mark.parametrize(
    ("pattern", "nested"),
    [
        ("(a+)+$", True),
        ("(a*)*", True),
        ("(?:ab+){2,}", True),
        ("((x+)y)*", True),
        ("(a|b+)+", True),
        ("(a{2})+", True),
        ("(?=(a+)+)", True),
        ("a+b*", False),
        ("(ab)+", False),
        ("(a+)?", False),
        (r"\(a+\)+", False),
        ("[(]a+[)]+", False),
        (r"[\]+]+", False),
        ("(a{1})*", False),
        (r"\bBIP-?\d{1,4}\b", False),
        ("a{,3}", False),
        ("x{2}", False),
        ("(a?)+", False),
    ],
)
def test_the_star_height_check_scans_the_pattern(pattern: str, nested: bool) -> None:
    assert _policy()._nested_repeat(pattern) is nested


def test_load_uses_no_private_parser_and_no_wall_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    policy = _policy()
    source = Path(policy.__file__).read_text(encoding="utf-8")
    assert "re._parser" not in source and "sre_parse" not in source

    def no_clock() -> float:
        raise AssertionError("load read the clock")

    monkeypatch.setattr(time, "perf_counter", no_clock)
    monkeypatch.setattr(time, "monotonic", no_clock)
    assert policy.load().data["k_max"] == 50


def test_bind_caches_the_version_and_binds_obs(monkeypatch: pytest.MonkeyPatch) -> None:
    policy = _policy()
    from reader.obs import versions

    monkeypatch.setattr(policy, "_BOUND", [None])
    monkeypatch.setattr(versions, "POLICY", versions.POLICY)
    monkeypatch.setattr(policy, "effective_slots", lambda: dict(SLOTS))
    loaded, version = policy.bind()
    assert version == policy.policy_version(loaded, slots=SLOTS)
    assert versions.current_policy_version() == version
    computed = versions.policy_version
    calls: list[int] = []

    def counted(found: Any) -> str:
        calls.append(1)
        result: str = computed(found)
        return result

    monkeypatch.setattr(versions, "policy_version", counted)
    assert policy.current() == (loaded, version) and calls == []  # same slots: the bound pair, not recomputed


def test_current_follows_a_judge_slot_change(monkeypatch: pytest.MonkeyPatch) -> None:
    policy = _policy()
    from reader.obs import versions

    monkeypatch.setattr(policy, "_BOUND", [None])
    monkeypatch.setattr(versions, "POLICY", versions.POLICY)
    monkeypatch.setattr(policy, "effective_slots", lambda: dict(SLOTS))
    loaded, version = policy.bind()
    other = {"judge.find": "another"}
    monkeypatch.setattr(policy, "effective_slots", lambda: dict(other))
    moved = policy.current()
    assert moved == (loaded, policy.policy_version(loaded, slots=other)) and moved[1] != version
    assert versions.current_policy_version() == moved[1]  # SRV-OBS's POLICY moves with it
    assert policy.current() == moved

    def unreadable() -> dict[str, str]:
        raise policy.PolicyError("config_unavailable")

    monkeypatch.setattr(policy, "effective_slots", unreadable)
    assert policy.current() == moved  # an unreadable config keeps the bound pair


def test_current_reads_the_slots_from_the_bound_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    policy = _policy()
    from reader.obs import versions

    monkeypatch.setattr(policy, "_BOUND", [None])
    monkeypatch.setattr(versions, "POLICY", versions.POLICY)
    seen: list[Path | None] = []

    def slots(config_path: Path | None = None) -> dict[str, str]:
        seen.append(config_path)
        return dict(SLOTS)

    monkeypatch.setattr(policy, "effective_slots", slots)
    config = tmp_path / "reader.yaml"
    policy.bind(config)
    policy.current()
    assert seen == [config, config]


def _settings_env(tmp_path: Path) -> Any:
    from reader.serve import main

    config = tmp_path / "reader.yaml"
    config.write_text(CONFIG % (MAT_RU, MAT_EN), encoding="utf-8")
    return main.Env.read({"READER_CONFIG": str(config), "READER_SECRETS_ROOT": str(tmp_path / "none")})


@pytest.mark.parametrize("start", ["_settings", "_run_worker"])
def test_a_bad_policy_stops_the_settings_load(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, start: str
) -> None:
    """Through serve.main's own settings load (every api and worker start), not only bind_policy."""
    policy = _policy()
    from reader.serve import main

    data = _shipped()
    data["k_max"] = 0
    bad = tmp_path / "policy.json"
    bad.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(policy, "POLICY_FILE", bad)
    monkeypatch.setattr(policy, "_BOUND", [None])
    policy.policy.cache_clear()
    try:
        with pytest.raises(main.Failure) as caught:
            getattr(main, start)(_settings_env(tmp_path))
        assert caught.value.code == "policy_invalid"
    finally:
        policy.policy.cache_clear()


def test_a_bad_policy_stops_the_api_and_worker_start(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    policy = _policy()
    from reader.serve import main

    data = _shipped()
    data["k_max"] = 0
    bad = tmp_path / "policy.json"
    bad.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(policy, "POLICY_FILE", bad)
    monkeypatch.setattr(policy, "_BOUND", [None])
    policy.policy.cache_clear()
    try:
        with pytest.raises(main.Failure) as caught:
            main.bind_policy()
        assert caught.value.code == "policy_invalid"
    finally:
        policy.policy.cache_clear()

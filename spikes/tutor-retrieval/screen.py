"""Spike tutor-retrieval (V.tutor-retrieval, 2026-11-30): the free screen. For retrieval variants of the tutor, how
often a gold page reaches find's L1 cards (`gold_in_find`, NFR-TUTOR-3's predictor) and the sources the tutor
sends (`gold_in_sources`), with the gold-page bytes sent, against P2's configuration (rule (e), tutor find budget
21,000). Zero model calls, $0, local CPU; never the owner's stack, never imported by shipped code.

    cd server && uv run python ../spikes/tutor-retrieval/screen.py --art <artifact> --work <m1 work> --out <json>

The harness is spikes/tutor-find-m1/m1.py's (that file runs on import, so the few lines are repeated here): the
search tests' helpers seed the pilot's converter artifact into a throwaway pgvector container (testcontainers),
the real `search.embed` handler indexes it through the real embed service, whose encoder returns the bge-m3
vectors embed_m1.py computed (by sha256; a missing text is an error). Every variant calls the shipped
`reader.search.find.find` with the shipped `StoreCorpus`; policy variants are in-memory copies of the shipped
policy. The baseline passage rule is the shipped `reader.tutor.jobs.passages` (asserted equal to this file's
rule at its defaults on every question and configuration).

Axes (declared before the run; see RESULT.md for which came from the exploratory numpy pass):
  find configuration: budget (tutor budget_default/max), candidates_max, objective weights;
  query vector: dense (shipped), or PRF (Rocchio: q + a * mean of the top-m span vectors, renormalised; no model);
  passage rule: e (shipped), e1 (at most one primary per page), ec (primaries after rank K cut to C bytes),
                ew (e, then the pages before and after each kept primary's page, whole, if they fit).
Output: counts, bytes, flags and question ids only; never span text or span ids.
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import hashlib
import json
import os
import sys
import tempfile
import threading
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from statistics import mean
from typing import Any

import numpy as np
from ruamel.yaml import YAML

SERVER = Path(__file__).resolve().parents[2] / "server"
REPO = SERVER.parent
sys.path[:0] = [str(SERVER / "src"), str(SERVER / "tests")]

# (name, budget, candidates_max, lexeme_weight, relevance_weight, query)
CONFIGS: tuple[tuple[str, int, int, float, float, str], ...] = (
    ("P2", 21_000, 50, 1, 1.0, "dense"),  # the shipped configuration (P2)
    ("cmax100", 21_000, 100, 1, 1.0, "dense"),
    ("cmax200", 21_000, 200, 1, 1.0, "dense"),
    ("rel_only", 21_000, 50, 0, 1.0, "dense"),  # objective: relevance elements only (no lexeme coverage)
    ("rel_x5", 21_000, 50, 1, 5.0, "dense"),
    ("rel_only_cmax100", 21_000, 100, 0, 1.0, "dense"),
    ("b42k_cmax100", 42_000, 100, 1, 1.0, "dense"),
    ("rel_only_b150k_cmax200", 150_000, 200, 0, 1.0, "dense"),  # many cards, so snippets can fill 21,000 bytes
    ("b15k", 15_000, 50, 1, 1.0, "dense"),
    ("b42k", 42_000, 50, 1, 1.0, "dense"),
    ("rel_only_b42k", 42_000, 50, 0, 1.0, "dense"),
    ("rel_only_b42k_cmax75", 42_000, 75, 0, 1.0, "dense"),
    ("rel_only_b42k_cmax100", 42_000, 100, 0, 1.0, "dense"),
    ("rel_only_prf_m5_a0.3", 21_000, 50, 0, 1.0, "prf:5:0.3"),
    ("prf_m5_a0.3", 21_000, 50, 1, 1.0, "prf:5:0.3"),
    ("prf_m20_a1.0", 21_000, 50, 1, 1.0, "prf:20:1.0"),
)
RULES: tuple[tuple[str, dict[str, Any]], ...] = (
    ("e", {}),
    ("e1", {"per_page": True}),
    ("ec20_400", {"cut": (20, 400)}),
    ("ec0_600", {"cut": (0, 600)}),
    ("ew", {"widen": True}),
    ("e1c0_300", {"per_page": True, "cut": (0, 300)}),  # explore.py's best recall (snippets, one per page)
    ("e1w", {"per_page": True, "widen": True}),
)


def questions() -> list[dict[str, Any]]:
    """VEC-TUTOR-7: questions-v2 with v03 replaced by t01, in id order (as m1.py)."""
    yaml = YAML(typ="safe")
    v2 = yaml.load((REPO / "spikes/embeddings-local/questions-v2.yaml").read_text(encoding="utf-8"))["questions"]
    fixed = yaml.load((REPO / "spec/fixtures/SRV-TUTOR/bench-fixed.yaml").read_text(encoding="utf-8"))["questions"]
    out = [q for q in v2 if q["id"] != "v03"] + fixed
    assert len(out) == 40 and len({q["id"] for q in out}) == 40
    return [{"id": q["id"], "gold_pages": [int(p) for p in q["gold_pages"]], "question": q["question"]} for q in out]


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class LookupEncoder:
    """The embed service's `Encoder` over embed_m1.py's vectors; a question may get a PRF vector instead."""

    def __init__(self, work: Path, spans: list[dict[str, Any]]) -> None:
        from reader.search.chunking import windows

        keys = json.loads((work / "keys.json").read_text())
        self.vectors = np.frombuffer((work / "vectors.f32").read_bytes(), dtype="<f4").reshape(len(keys), 1024)
        self.rows = {k: i for i, k in enumerate(keys)}
        self.lock = threading.Lock()
        win_span, win_row = [], []
        for i, s in enumerate(spans):
            for w in windows(str(s["text"]), 1200, 200, 80):
                win_span.append(i)
                win_row.append(self.rows[sha(w.passage)])
        self.win_span = np.array(win_span)
        self.win = self.vectors[win_row].astype(np.float64)
        self.n = len(spans)
        self.mode: dict[str, str] = {}  # question sha -> "dense" | "prf:m:a"

    def _prf(self, q: np.ndarray, m: int, a: float) -> np.ndarray:
        scores = self.win @ q
        best = np.full(self.n, -9.0)
        np.maximum.at(best, self.win_span, scores)
        top = set(np.argsort(-best)[:m].tolist())
        first = {}
        for j, i in enumerate(self.win_span.tolist()):  # each span's first window as its vector
            if i in top and i not in first:
                first[i] = j
        out = q + a * self.win[list(first.values())].mean(0)
        return out / np.linalg.norm(out)

    def encode(self, kind: str, texts: list[str]) -> list[list[float]]:
        del kind
        out = []
        for t in texts:
            v = self.vectors[self.rows[sha(t)]].astype(np.float64)
            mode = self.mode.get(sha(t), "dense")
            if mode.startswith("prf:"):
                _, m, a = mode.split(":")
                v = self._prf(v, int(m), float(a))
            out.append(v.tolist())
        return out


def select(cards: Sequence[Mapping[str, Any]], by_page: Mapping[int, Sequence[Any]], by_id: Mapping[str, Any], *,
           per_page: bool = False, cut: tuple[int, int] | None = None, widen: bool = False) -> list[list[Any]]:
    """The tutor's rule (e) as shipped (`reader.tutor.jobs.passages`) at the defaults, with three switches."""
    from reader.tutor import params
    from reader.tutor.answer import cut_bytes, sources_bytes
    from reader.tutor.jobs import _runs, _spans

    taken: dict[str, tuple[int, Any]] = {}
    primary: dict[str, int] = {}

    def fits(trial: Mapping[str, tuple[int, Any]]) -> bool:
        runs = _runs(trial)
        return len(runs) <= params.SOURCES_MAX and sources_bytes(_spans(runs, {})) <= params.SOURCES_BYTES_MAX

    pages_seen: set[int] = set()
    l1 = [card for card in cards if card.get("layer") == "L1"]
    for rank, card in enumerate(l1):
        own = by_id.get(str(card["id"]))
        if own is None or own.locator in taken:
            continue
        if per_page and own.page in pages_seen:
            continue
        row = own if cut is None or rank < cut[0] else dataclasses.replace(own, text=cut_bytes(own.text, cut[1]))
        trial = {**taken, own.locator: (rank, row)}
        if not fits(trial):
            break
        taken = trial
        primary[own.locator] = rank
        pages_seen.add(own.page)

    def add_page(page: int, rank: int) -> None:
        nonlocal taken
        new = {r.locator: (rank, r) for r in by_page.get(page, ())
               if r.locator not in taken or taken[r.locator][1].text != r.text}
        if new and fits(trial := {**taken, **{k: (min(rank, taken[k][0]) if k in taken else rank, r)
                                              for k, (_, r) in new.items()}}):
            taken = trial

    for loc, rank in list(primary.items()):
        add_page(by_id[loc].page, rank)
    if widen:
        for loc, rank in list(primary.items()):
            for p in (by_id[loc].page - 1, by_id[loc].page + 1):
                add_page(p, rank)
    return _spans(_runs(taken), primary)


async def measure(art: Path, work: Path) -> dict[str, Any]:
    from search import conftest as sc
    from testcontainers.community.postgres import PostgresContainer

    from reader.ingest import views
    from reader.search import embed_service, params
    from reader.search import policy as policy_mod
    from reader.search.corpus import StoreCorpus
    from reader.search.find import Caller, Deps, find
    from reader.tutor import params as tutor_params
    from reader.tutor.answer import build_prompt
    from reader.tutor.jobs import passages

    spans = [json.loads(line) for line in (art / "spans.jsonl").open(encoding="utf-8")]
    outline = json.loads((art / "outline.json").read_text(encoding="utf-8"))
    manifest = json.loads((art / "manifest.json").read_text(encoding="utf-8"))
    qs = questions()
    encoder = LookupEncoder(work, spans)
    server = embed_service.make_server(encoder, "127.0.0.1", 0, model_id=params.MODEL_ID)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    os.environ["READER_EMBED_URL"] = f"http://127.0.0.1:{server.server_address[1]}"
    password = "pw-" + uuid.uuid4().hex[:16]
    records: list[dict[str, Any]] = []
    with PostgresContainer(sc.PG_IMAGE, username="postgres", password=password, dbname="postgres",
                           driver=None) as c, tempfile.TemporaryDirectory() as tmp:
        pg = sc.Pg(c.get_container_host_ip(), int(c.get_exposed_port(5432)), "postgres", password, "postgres")
        w = await sc.world(pg, Path(tmp))
        os.environ["READER_CONFIG"] = str(w.config_path)
        owner = w.users["ivan"]
        ingest = await sc.add_material(
            w, "ivan", sc.MAT_RU, [(int(s["page"]), str(s["text"])) for s in spans],
            kinds=[str(s["kind"]) for s in spans],
            outline=[(int(o["level"]), str(o["title"]), o["page"]) for o in outline])
        await sc.embed_material(w, ingest, sc.MAT_RU)
        shipped = policy_mod.policy()
        version = policy_mod.policy_version(shipped)
        assert shipped.data["channels"]["tutor"]["budget_default"] == 21_000  # P2's configuration is the shipped one
        caller = Caller(owner, ("owner",), True)
        async with w.engine.connect() as conn:
            all_pages = sorted({int(s["page"]) for s in spans})
            rows = await views.active_page_rows(conn, owner, sc.MAT_RU, all_pages)
            by_id = {r.locator: r for r in rows}
            by_page: dict[int, list[Any]] = {}
            for r in rows:
                by_page.setdefault(r.page, []).append(r)
            for q in qs:
                gold = set(q["gold_pages"])
                rec: dict[str, Any] = {"id": q["id"], "configs": {}}
                for name, budget, cmax, lex, rel, query in CONFIGS:
                    data = {**shipped.data, "candidates_max": cmax,
                            "objective": {**shipped.data["objective"], "lexeme_weight": lex,
                                          "relevance_weight": rel},
                            "channels": {**shipped.data["channels"], "tutor": {
                                "budget_default": budget, "budget_max": budget}}}
                    pol = dataclasses.replace(shipped, data=data)
                    encoder.mode[sha(q["question"])] = query
                    resp = await find(caller, "tutor", q["question"], deps=Deps(
                        corpus=StoreCorpus(conn, pol, sc.MAT_RU), policy=pol, policy_version=lambda: version))
                    l1 = [cd for cd in resp["cards"] if cd["layer"] == "L1" and cd["id"] in by_id]
                    crec: dict[str, Any] = {"l1_cards": len(l1),
                                            "gold_in_find": any(by_id[cd["id"]].page in gold for cd in l1)}
                    for rule, kw in RULES:
                        chosen = select(resp["cards"], by_page, by_id, **kw)
                        if not kw:  # the shipped rule: the same passages as reader.tutor.jobs.passages
                            pages = {by_id[cd["id"]].page for cd in l1}
                            ship = passages(resp["cards"], [r for p in sorted(pages) for r in by_page[p]])
                            assert [[s.span_id for s in p] for p in ship] == [[s.span_id for s in p] for p in chosen]
                        flat = [s for p in chosen for s in p]
                        on_gold = [len(s.text.encode("utf-8")) for s in flat if s.page in gold]
                        prompt = build_prompt(q["question"], None, chosen)
                        crec[rule] = {"gold_in_sources": bool(on_gold), "gold_bytes": sum(on_gold),
                                      "source_bytes": sum(len(s.text.encode("utf-8")) for s in flat),
                                      "sources": len(chosen), "prompt_bytes": len(prompt.text.encode("utf-8")),
                                      "dropped_by_prompt": len(chosen) - len(prompt.sources),
                                      "gold_pages_sent": len({s.page for s in flat} & gold)}
                    rec["configs"][name] = crec
                encoder.mode.pop(sha(q["question"]), None)
                records.append(rec)

    base = {r["id"]: r["configs"]["P2"]["e"] for r in records}
    summary: dict[str, Any] = {}
    for name, *_ in CONFIGS:
        row: dict[str, Any] = {
            "gold_in_find": sum(r["configs"][name]["gold_in_find"] for r in records),
            "l1_cards_mean": round(mean(r["configs"][name]["l1_cards"] for r in records), 1)}
        for rule, _ in RULES:
            vals = {r["id"]: r["configs"][name][rule] for r in records}
            found = [i for i, v in vals.items() if v["gold_in_sources"]]
            p2_found = [i for i, v in base.items() if v["gold_in_sources"]]
            row[rule] = {
                "gold_in_sources": len(found),
                "gained_ids": sorted(set(found) - set(p2_found)), "lost_ids": sorted(set(p2_found) - set(found)),
                "gold_bytes_mean_on_p2_found": round(mean(vals[i]["gold_bytes"] for i in p2_found)),
                "less_gold_than_p2": sorted(i for i in p2_found if vals[i]["gold_bytes"] < base[i]["gold_bytes"]),
                "source_bytes_mean": round(mean(v["source_bytes"] for v in vals.values())),
                "prompt_bytes_max": max(v["prompt_bytes"] for v in vals.values()),
                "dropped_by_prompt": sum(v["dropped_by_prompt"] for v in vals.values()),
            }
        summary[name] = row
    return {"spike": "tutor-retrieval", "model_calls": 0, "usd": 0,
            "artifact": {k: manifest[k] for k in ("material_sha256", "converter_version", "span_count",
                                                  "outline_count", "spans_sha256") if k in manifest},
            "policy_version": version, "sources_bytes_max": tutor_params.SOURCES_BYTES_MAX,
            "configs": [list(c) for c in CONFIGS], "rules": [[r, kw] for r, kw in RULES],
            "summary": summary, "questions": records}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--art", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    result = asyncio.run(measure(a.art, a.work))
    a.out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    for name, row in result["summary"].items():
        print(name, "find", row["gold_in_find"], {r: (row[r]["gold_in_sources"], row[r]["gold_bytes_mean_on_p2_found"],
                                                       len(row[r]["less_gold_than_p2"])) for r, _ in RULES})


if __name__ == "__main__":
    main()

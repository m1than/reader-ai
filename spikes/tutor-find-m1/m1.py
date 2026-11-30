"""Spike tutor-find-m1 (SRV-TUTOR kl_revision measurement_plan.free, M1): which sources each tutor retrieval
variant sends for the 40 VEC-TUTOR-7 questions, after FR-TUTOR-6's 29,000-byte drop rule. Zero model calls.

    cd server && uv run python ../spikes/tutor-find-m1/m1.py questions --work <work>      # the 40 questions
    cd server && uv run python ../spikes/tutor-find-m1/m1.py measure --art <artifact> --work <work> --out <json>

The shipped code runs unchanged against a throwaway pgvector container (testcontainers, the search tests' pinned
image; never the owner's stack): the search tests' own helpers (server/tests/search/conftest.py `world`,
`add_material`, `embed_material`) seed the pilot's converter artifact as a sealed, active r2 pack with profile
language ru, and the real `search.embed` handler indexes it. The embed service is the real
`reader.search.embed_service` HTTP server whose encoder looks up the bge-m3 vectors embed_m1.py computed (by the
sha256 of each text; a missing text is an error, never a stand-in vector).

Variants (each through `reader.tutor.answer.build_prompt` with no cell, the bench's case):
  a: today's merged path: `reader.search.store.search(k=8)`, span_ids = [span_id], `candidate_span_ids`;
  b: `find(channel tutor, budget 10,500)`'s L1 card ids in response order;
  c: b, then each card's first `spn:` next id in the same order, no repeats (this revision, VEC-TUTOR-9);
  d: c, then each card's previous span in reading order in the same order, no repeats.
Wider context (2026-11-29, after P1: the owner's option "wider context"). Each sends passages: runs of
consecutive spans on one page (split at a page break), each span cut to span_bytes_max and joined by "\\n",
one source per passage, ordered by the rank of the card that brought its spans in; sized as the prompt's JSON
(`ensure_ascii=False`) within a 21,000-byte sources budget AND the 29,000-byte prompt cap:
  e0: each L1 card's whole page in card order, pages deduplicated, the drop rule only (lowest passage first);
  e:  every primary first (as b), then, card by card in rank order, the card's whole page if it still fits;
  f:  every primary first, then card by card the card's 2026-11-23 chunk (the removed `chunk_spans`, frozen
      below: page-local 1,200-character windows, 200 overlap; the chunk the span overlaps most) if it fits;
  g:  every primary first, then rounds k = 1, 2, ...: card by card, the span k after and then k before it in
      reading order (crossing pages), each if it still fits, until a round adds nothing;
  h:  every primary first, then card by card the next span in reading order (c's neighbour, which may sit on the
      next page) if it fits, then card by card the card's whole page if it still fits;
  p:  (budgets only) the primaries alone under the same byte budget, for reference.
Option (a): each question again at the find budgets in BUDGETS (the tutor channel's default and max raised in
memory), with c, p, e, h; and quote_windows (n-word windows over page text covering more than 3 spans).
Output: counts, bytes, pages-hit flags and question ids only; never span text or span ids.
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
import time
import uuid
from pathlib import Path
from statistics import mean
from typing import Any

import numpy as np
from ruamel.yaml import YAML

SERVER = Path(__file__).resolve().parents[2] / "server"
REPO = SERVER.parent
sys.path[:0] = [str(SERVER / "src"), str(SERVER / "tests")]

BUDGET = 10_500  # the revision's channels.tutor.budget_default (paired SRV-SEARCH change)
VARIANTS = ("a", "b", "c", "d")
WIDE = ("e0", "e", "f", "g", "h")
RETRIEVE_K = 8  # variant (a): the pre-revision tutor's search k (bounds.retrieve_k, removed by the revision)
SOURCES_BUDGET = 21_000  # bounds.prompt_bytes_max − bounds.question_cell_bytes_max (29,000 − 8,000)
BUDGETS = (10_500, 15_000, 21_000, 42_000, 150_000)  # option (a): tutor find budgets; 150,000 = the largest channel max (pipeline)
CHUNK = (1200, 200, 80)  # the 2026-11-23 chunk parameters (size, overlap, min), as in spikes/tutor-chunks


def old_chunk_of(rows: list[Any]) -> dict[int, tuple[int, ...]]:
    """The removed SRV-SEARCH `chunk_spans` (server/src/reader/search/chunking.py at a1826b7^), frozen: per page,
    spans whitespace-collapsed and joined by one space, windows of CHUNK, each chunk the spans it intersects.
    Returns, for each span (row index), the chunk it overlaps most (the first on a tie)."""
    size, overlap, min_len = CHUNK
    by_page: dict[int, list[int]] = {}
    for i, r in enumerate(rows):
        by_page.setdefault(r.page, []).append(i)
    best: dict[int, tuple[int, tuple[int, ...]]] = {}
    for idx in by_page.values():
        text, ranges = "", []
        for i in idx:
            body = " ".join(rows[i].text.split())
            if not body:
                continue
            if text:
                text += " "
            ranges.append((i, len(text), len(text) + len(body)))
            text += body
        for start in range(0, max(len(text) - overlap, 1), size - overlap):
            piece = text[start : start + size]
            if len(piece) < min_len:
                continue
            stop = start + len(piece)
            members = tuple(i for i, a, b in ranges if a < stop and b > start)
            for i, a, b in ranges:
                o = min(b, stop) - max(a, start)
                if o > 0 and (i not in best or o > best[i][0]):
                    best[i] = (o, members)
    return {i: m for i, (_, m) in best.items()}


def questions() -> list[dict[str, Any]]:
    """VEC-TUTOR-7: questions-v2 with v03 replaced by t01, in id order."""
    yaml = YAML(typ="safe")
    v2 = yaml.load((REPO / "spikes/embeddings-local/questions-v2.yaml").read_text(encoding="utf-8"))["questions"]
    fixed = yaml.load((REPO / "spec/fixtures/SRV-TUTOR/bench-fixed.yaml").read_text(encoding="utf-8"))["questions"]
    out = [q for q in v2 if q["id"] != "v03"] + fixed
    assert len(out) == 40 and len({q["id"] for q in out}) == 40
    return [{"id": q["id"], "gold_pages": [int(p) for p in q["gold_pages"]], "question": q["question"]} for q in out]


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class LookupEncoder:
    """The embed service's `Encoder`: the precomputed bge-m3 vector of each text, by its sha256."""

    def __init__(self, work: Path) -> None:
        keys = json.loads((work / "keys.json").read_text())
        vectors = np.frombuffer((work / "vectors.f32").read_bytes(), dtype="<f4").reshape(len(keys), 1024)
        self.rows = {k: i for i, k in enumerate(keys)}
        self.vectors = vectors
        self.lock = threading.Lock()

    def encode(self, kind: str, texts: list[str]) -> list[list[float]]:
        del kind
        return [self.vectors[self.rows[sha(t)]].astype(float).tolist() for t in texts]


def dedupe(ids: list[str]) -> list[str]:
    return list(dict.fromkeys(ids))


def score(prompt_sources: Any, gold: set[int]) -> dict[str, Any]:
    sizes = [len(s.text.encode("utf-8")) for s in prompt_sources]
    on_gold = [n for s, n in zip(prompt_sources, sizes, strict=True) if s.page in gold]
    return {"sources": len(sizes), "source_bytes": sum(sizes), "gold_in_sources": bool(on_gold),
            "gold_spans": len(on_gold), "gold_bytes": sum(on_gold)}


async def measure(art: Path, work: Path, p1: dict[str, bool]) -> dict[str, Any]:
    from search import conftest as sc  # the SRV-SEARCH tests' helpers (world, add_material, embed_material)
    from testcontainers.community.postgres import PostgresContainer

    from reader.ingest import views
    from reader.search import embed_service, params
    from reader.search import policy as policy_mod
    from reader.search import store
    from reader.search.cards import SEPARATOR_TOKENS, text_of
    from reader.search.corpus import StoreCorpus
    from reader.search.find import Caller, Deps, find
    from reader.search.policy import estimate
    from reader.tutor import params as tutor_params
    from reader.tutor.answer import Span, build_prompt, cut_bytes, normalize
    from reader.tutor.jobs import passages as shipped_passages

    def candidate_ids(cards: list[dict[str, Any]]) -> list[str]:
        """Variant (c) frozen as shipped before kl_revision_wide (VEC-TUTOR-9 at 40c77fb): the L1 card ids in
        order, then each L1 card's first `spn:` next id, no repeats, locators only."""
        l1 = [card for card in cards if card.get("layer") == "L1"]
        ordered = [str(card["id"]) for card in l1]
        for card in l1:
            after = next((str(n) for n in card.get("next", ()) if str(n).startswith("spn:")), None)
            if after is not None:
                ordered.append(after)
        return [i for i in dict.fromkeys(ordered) if i.startswith("spn:")]

    def candidate_span_ids(hits: list[Any]) -> list[str]:
        """Variant (a) frozen as recorded at 1dc2990 (the tutor's pre-revision rule, removed from reader.tutor):
        every hit's primary span in rank order, then its other chunk spans, no repeats."""
        ordered = [hit.span_id for hit in hits]
        for hit in hits:
            ordered.extend(s for s in hit.span_ids if s != hit.span_id)
        return list(dict.fromkeys(ordered))

    spans = [json.loads(line) for line in (art / "spans.jsonl").open(encoding="utf-8")]
    outline = json.loads((art / "outline.json").read_text(encoding="utf-8"))
    manifest = json.loads((art / "manifest.json").read_text(encoding="utf-8"))
    qs = questions()
    server = embed_service.make_server(LookupEncoder(work), "127.0.0.1", 0, model_id=params.MODEL_ID)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    os.environ["READER_EMBED_URL"] = f"http://127.0.0.1:{server.server_address[1]}"
    password = "pw-" + uuid.uuid4().hex[:16]
    with PostgresContainer(sc.PG_IMAGE, username="postgres", password=password, dbname="postgres",
                           driver=None) as c, tempfile.TemporaryDirectory() as tmp:
        pg = sc.Pg(c.get_container_host_ip(), int(c.get_exposed_port(5432)), "postgres", password, "postgres")
        w = await sc.world(pg, Path(tmp))
        # policy_version reads the judge slots from the test config (none), so the version is this run's only
        os.environ["READER_CONFIG"] = str(w.config_path)
        owner = w.users["ivan"]
        t0 = time.monotonic()
        ingest = await sc.add_material(
            w, "ivan", sc.MAT_RU, [(int(s["page"]), str(s["text"])) for s in spans],
            kinds=[str(s["kind"]) for s in spans],
            outline=[(int(o["level"]), str(o["title"]), o["page"]) for o in outline])
        seeded_s = time.monotonic() - t0
        await sc.embed_material(w, ingest, sc.MAT_RU)
        indexed_s = time.monotonic() - t0 - seeded_s
        windows = await sc.scalar(w.engine, "SELECT count(*) FROM search_span_vectors")
        loaded_policy = policy_mod.policy()
        version = policy_mod.policy_version(loaded_policy)
        channels = loaded_policy.data["channels"]
        budget_policies = {  # in memory only: the tutor channel's default and max raised to each budget
            b: dataclasses.replace(loaded_policy, data={**loaded_policy.data, "channels": {
                **channels, "tutor": {**channels["tutor"], "budget_default": b, "budget_max": b}}})
            for b in BUDGETS}
        caller = Caller(owner, ("owner",), True)
        records: list[dict[str, Any]] = []
        quote_windows: dict[str, Any] = {}
        costs: list[float] = []
        async with w.engine.connect() as conn:
            pack = await views.active_pack(conn, owner, sc.MAT_RU)
            assert pack is not None
            rows = await views.pack_spans(conn, pack)
            order = [s.locator for s in rows]
            previous = {loc: order[i - 1] for i, loc in enumerate(order) if i > 0 and loc is not None}
            index = {loc: i for i, loc in enumerate(order) if loc is not None}
            cut = [cut_bytes(r.text, tutor_params.SPAN_BYTES_MAX) for r in rows]
            nbytes = [len(t.encode("utf-8")) for t in cut]
            page_rows: dict[int, list[int]] = {}
            for i, r in enumerate(rows):
                page_rows.setdefault(r.page, []).append(i)
            page_bytes = {p: sum(nbytes[i] for i in idx) for p, idx in page_rows.items()}
            chunk_of = old_chunk_of(rows)
            # FR-TUTOR-8's citation cap: how often does a window of n consecutive words on one page (a page
            # passage, normalised as the tutor checks quotes) cover more than spans_per_block_max spans?
            for n_words in (5, 15, 30):
                total = over = 0
                for idx in page_rows.values():
                    owner_of = [i for i in idx for _ in normalize(cut[i]).split()]
                    for s in range(max(len(owner_of) - n_words + 1, 0)):
                        total += 1
                        over += len(set(owner_of[s : s + n_words])) > tutor_params.SPANS_PER_BLOCK_MAX
                quote_windows[str(n_words)] = {"windows": total, "over_3_spans": over,
                                               "share": round(over / total, 4) if total else None}

            def passages(origin: dict[int, int]) -> list[list[int]]:
                """Runs of consecutive selected rows on one page, ordered by their best (lowest) origin rank."""
                runs: list[list[int]] = []
                for i in sorted(origin):
                    if runs and runs[-1][-1] == i - 1 and rows[i - 1].page == rows[i].page:
                        runs[-1].append(i)
                    else:
                        runs.append([i])
                return sorted(runs, key=lambda run: (min(origin[i] for i in run), run[0]))

            def sizes(question: str, runs: list[list[int]]) -> tuple[int, int]:
                src = [{"id": f"s{n + 1}", "page": rows[run[0]].page, "text": "\n".join(cut[i] for i in run)}
                       for n, run in enumerate(runs)]
                return (len(json.dumps(src, ensure_ascii=False).encode("utf-8")),
                        len(json.dumps({"question": question, "cell": None, "sources": src},
                                       ensure_ascii=False).encode("utf-8")))

            def fits(question: str, origin: dict[int, int]) -> bool:
                s, p = sizes(question, passages(origin))
                return s <= SOURCES_BUDGET and p <= tutor_params.PROMPT_BYTES_MAX

            def add(question: str, origin: dict[int, int], new: list[int], rank: int) -> bool:
                fresh = [i for i in new if i not in origin]
                if not fresh:
                    return False
                trial = {**origin, **{i: rank for i in fresh}}
                if fits(question, trial):
                    origin.update({i: rank for i in fresh})
                    return True
                return False

            def wide(name: str, question: str, prim: list[int], nxt: dict[int, int]) -> dict[int, int]:
                origin: dict[int, int] = {}
                if name == "e0":  # whole pages in card order, then the drop rule from the last passage
                    for rank, i in enumerate(prim):
                        for j in page_rows[rows[i].page]:
                            origin.setdefault(j, rank)
                    while origin and not fits(question, origin):
                        last = passages(origin)[-1]
                        for j in last:
                            del origin[j]
                    return origin
                for rank, i in enumerate(prim):  # primaries in rank order until one does not fit (drop order)
                    if i not in origin and not add(question, origin, [i], rank):
                        break
                prim = [i for i in prim if i in origin]  # a prefix of the cards, so ranks are unchanged
                if name == "p":  # primaries only, under the same byte budget (reference)
                    return origin
                if name == "h":  # every primary, then each card's next span, then each card's whole page
                    for rank, i in enumerate(prim):
                        if i in nxt:
                            add(question, origin, [nxt[i]], rank)
                if name in ("e", "f", "h"):
                    for rank, i in enumerate(prim):
                        unit = list(chunk_of.get(i, (i,))) if name == "f" else page_rows[rows[i].page]
                        add(question, origin, unit, rank)
                    return origin
                k = 1
                while k < len(rows):  # g: stop at the first round whose new spans all fail to fit
                    fresh = grew = False
                    for rank, i in enumerate(prim):
                        for j in (i + k, i - k):
                            if 0 <= j < len(rows) and j not in origin:
                                fresh = True
                                grew = add(question, origin, [j], rank) or grew
                    if fresh and not grew:
                        break
                    k += 1
                return origin

            def wide_score(question: str, origin: dict[int, int], prim: list[int], gold: set[int]) -> dict[str, Any]:
                runs = passages(origin)
                src_bytes, prompt_bytes = sizes(question, runs)
                text_bytes = sum(nbytes[i] for i in origin)
                on_gold = [i for i in origin if rows[i].page in gold]
                gold_bytes = sum(nbytes[i] for i in on_gold)
                touched = {rows[i].page for i in on_gold}
                return {"sources": len(runs), "spans": len(origin), "source_bytes": text_bytes,
                        "sources_json_bytes": src_bytes, "prompt_bytes": prompt_bytes,
                        "primaries_kept": sum(i in origin for i in prim), "gold_in_sources": bool(on_gold),
                        "gold_spans": len(on_gold), "gold_bytes": gold_bytes,
                        "gold_page_coverage": round(gold_bytes / sum(page_bytes[p] for p in touched), 3)
                        if touched else None,
                        "density": round(gold_bytes / text_bytes, 3) if text_bytes else 0.0,
                        "passage_bytes_mean": round(text_bytes / len(runs)) if runs else 0}

            sent_ids: list[list[str]] = []

            async def sources(ids: list[str], question: str, gold: set[int]) -> dict[str, Any]:
                ids = ids[: tutor_params.SOURCES_MAX]
                loaded = await views.active_span_texts(conn, owner, ids)
                prompt = build_prompt(question, None, [Span(i, loaded[i][0], loaded[i][1]) for i in ids if i in loaded])
                sent_ids.append([s.span_id for s in prompt.sources])
                return {**score(prompt.sources, gold), "prompt_bytes": len(prompt.text.encode("utf-8"))}

            for q in qs:
                gold = set(q["gold_pages"])
                rec: dict[str, Any] = {"id": q["id"]}
                found = await store.search(w.engine, owner, q["question"], RETRIEVE_K, sc.MAT_RU)
                rec["a"] = {"hits": len(found.results), "degraded": found.degraded,
                            **await sources(candidate_span_ids(found.results), q["question"], gold)}
                sent_ids.clear()
                t1 = time.monotonic()
                response = await find(caller, "tutor", q["question"], budget=BUDGET, deps=Deps(
                    corpus=StoreCorpus(conn, loaded_policy), policy=loaded_policy, policy_version=lambda: version))
                find_ms = round(1000 * (time.monotonic() - t1))
                l1 = [card for card in response["cards"] if card["layer"] == "L1" and card["id"].startswith("spn:")]
                costs.extend(estimate(text_of({**card, "judged": False})) + SEPARATOR_TOKENS for card in l1)
                primaries = [card["id"] for card in l1]
                nexts = [next((n for n in card["next"] if n.startswith("spn:")), None) for card in l1]
                prevs = [previous.get(card["id"]) for card in l1]
                pages = await views.active_span_texts(conn, owner, primaries)
                rec["find"] = {"cards": len(response["cards"]), "l1_cards": len(l1), "ms": find_ms,
                               "degraded": bool(response.get("degraded")),
                               "gold_in_find": any(pages[i][0] in gold for i in primaries if i in pages)}
                b = dedupe(primaries)
                c_ids = candidate_ids(response["cards"])  # the shipped rule (VEC-TUTOR-9)
                assert c_ids == dedupe(b + [n for n in nexts if n])  # equals the rule as recorded at 1dc2990
                d_ids = dedupe(c_ids + [p for p in prevs if p])
                prim = list(dict.fromkeys(index[i] for i in b if i in index))
                nxt = {index[card["id"]]: index[n] for card, n in zip(l1, nexts, strict=True)
                       if n in index and card["id"] in index}  # the card's first `spn:` next (c's rule)
                for name, ids in (("b", b), ("c", c_ids), ("d", d_ids)):
                    rec[name] = {"candidates": len(ids), **await sources(ids, q["question"], gold)}
                    sent = {index[s]: n for n, s in enumerate(sent_ids.pop()) if s in index}
                    ws = wide_score(q["question"], sent, prim, gold)
                    rec[name].update({k: ws[k] for k in ("primaries_kept", "gold_page_coverage", "density")})
                for name in WIDE:
                    rec[name] = wide_score(q["question"], wide(name, q["question"], prim, nxt), prim, gold)
                rec["budgets"] = {}
                for budget, bpol in budget_policies.items():  # option (a): a larger tutor find budget
                    resp = await find(caller, "tutor", q["question"], budget=budget, deps=Deps(
                        corpus=StoreCorpus(conn, bpol), policy=bpol, policy_version=lambda: version))
                    bl1 = [cd for cd in resp["cards"] if cd["layer"] == "L1" and cd["id"].startswith("spn:")]
                    bprim = list(dict.fromkeys(index[cd["id"]] for cd in bl1 if cd["id"] in index))
                    bnext = [next((n for n in cd["next"] if n.startswith("spn:")), None) for cd in bl1]
                    bnxt = {index[cd["id"]]: index[n] for cd, n in zip(bl1, bnext, strict=True)
                            if n in index and cd["id"] in index}
                    bc = candidate_ids(resp["cards"])
                    brec: dict[str, Any] = {
                        "l1_cards": len(bl1), "gold_in_find": any(rows[i].page in gold for i in bprim),
                        "c": {"candidates": len(bc), **await sources(bc, q["question"], gold)}}
                    brec["c"]["dropped"] = len(dict.fromkeys(bc)) - len(sent_ids.pop())
                    for name in ("p", "e", "h"):
                        origin = wide(name, q["question"], bprim, bnxt)
                        ws = wide_score(q["question"], origin, bprim, gold)
                        ws["primaries_dropped"] = len(bprim) - ws["primaries_kept"]
                        brec[name] = ws
                        if name == "e":  # the Green function (kl_revision_wide) sends exactly variant (e)
                            pages_of = sorted({rows[i].page for i in bprim})
                            page_rows_ = await views.active_page_rows(conn, owner, sc.MAT_RU, pages_of)
                            shipped = [[s.span_id for s in p] for p in shipped_passages(resp["cards"], page_rows_)]
                            mine = [[order[i] for i in run] for run in passages(origin)]
                            brec["e"]["equals_shipped"] = shipped == mine
                    rec["budgets"][str(budget)] = brec
                if q["id"] in p1:
                    rec["p1_grounded"] = p1[q["id"]]
                records.append(rec)

    summary: dict[str, Any] = {}
    for v in VARIANTS + WIDE:
        vals = [r[v] for r in records]
        summary[v] = {
            "gold_in_sources": sum(r["gold_in_sources"] for r in vals),
            "sources_mean": round(mean(r["sources"] for r in vals), 1),
            "source_bytes_mean": round(mean(r["source_bytes"] for r in vals)),
            "prompt_bytes_max": max(r["prompt_bytes"] for r in vals),
            "gold_spans_mean": round(mean(r["gold_spans"] for r in vals), 2),
            "gold_bytes_mean": round(mean(r["gold_bytes"] for r in vals)),
        }
        if v == "a":
            continue
        hit = [r for r in vals if r["gold_in_sources"]]
        summary[v].update({
            "primaries_kept_mean": round(mean(r["primaries_kept"] for r in vals), 1),
            "gold_page_coverage_mean": round(mean(r["gold_page_coverage"] for r in hit), 3) if hit else None,
            "density_mean": round(mean(r["density"] for r in hit), 3) if hit else None,
        })
        if v in WIDE:
            summary[v]["spans_mean"] = round(mean(r["spans"] for r in vals), 1)
            summary[v]["sources_json_bytes_max"] = max(r["sources_json_bytes"] for r in vals)
        missed = [r[v] for r in records if r.get("p1_grounded") is False and r["find"]["gold_in_find"]]
        if missed:  # P1's in-find questions that were not grounded
            summary[v]["p1_in_find_ungrounded"] = {
                "n": len(missed), "gold_bytes_mean": round(mean(r["gold_bytes"] for r in missed)),
                "gold_page_coverage_mean": round(mean(r["gold_page_coverage"] or 0 for r in missed), 3)}
    summary["budgets"] = {}
    for budget in BUDGETS:
        bs = [r["budgets"][str(budget)] for r in records]
        found_n = sum(b["gold_in_find"] for b in bs)
        row: dict[str, Any] = {
            "l1_cards_mean": round(mean(b["l1_cards"] for b in bs), 1), "gold_in_find": found_n,
            "ceiling": round(found_n / len(bs), 3), "point_estimate": round(0.714 * found_n / len(bs), 3)}
        for v in ("c", "p", "e", "h"):
            vals = [b[v] for b in bs]
            hit = [x for x in vals if x["gold_in_sources"]]
            row[v] = {"gold_in_sources": sum(x["gold_in_sources"] for x in vals),
                      "source_bytes_mean": round(mean(x["source_bytes"] for x in vals)),
                      "prompt_bytes_max": max(x["prompt_bytes"] for x in vals),
                      "gold_bytes_mean": round(mean(x["gold_bytes"] for x in vals)),
                      "gold_page_coverage_mean": round(mean(x["gold_page_coverage"] for x in hit), 3)
                      if v != "c" else None}
            drop = [x["dropped"] if v == "c" else x["primaries_dropped"] for x in vals]
            row[v]["questions_cap_dropped"] = sum(d > 0 for d in drop)  # c: any source; p/e/h: any primary
            row[v]["dropped_mean"] = round(mean(drop), 1)
            if v == "e":
                row[v]["equals_shipped"] = sum(bool(x.get("equals_shipped")) for x in vals)
            # against the shipped tutor: (c) at 10,500 on its 28 in-find questions
            base = [(r["c"]["gold_bytes"], r["budgets"][str(budget)][v]["gold_bytes"], r.get("p1_grounded"), r["id"])
                    for r in records if r["find"]["gold_in_find"]]
            less = [(g, qid) for cb, wb, g, qid in base if wb < cb]
            row[v]["vs_c10500"] = {"n": len(base), "less_gold": len(less),
                                   "less_gold_p1_grounded": sum(bool(g) for g, _ in less),
                                   "less_gold_ids": [qid for _, qid in less],
                                   "gold_bytes_mean": round(mean(wb for _, wb, _, _ in base))}
        summary["budgets"][str(budget)] = row
    summary["quote_windows"] = quote_windows
    summary["find"] = {
        "gold_in_find": sum(r["find"]["gold_in_find"] for r in records),
        "l1_cards_mean": round(mean(r["find"]["l1_cards"] for r in records), 1),
        "l1_card_cost_mean_tokens": round(mean(costs), 1),
        "ms_p50": sorted(r["find"]["ms"] for r in records)[len(records) // 2],
        "degraded": sum(r["find"]["degraded"] for r in records),
    }
    c, a = summary["c"]["gold_in_sources"], summary["a"]["gold_in_sources"]
    summary["build_threshold_met"] = c >= a and c >= 26
    summary["p1_threshold_met"] = c == 40
    return {
        "spike": "tutor-find-m1", "model_calls": 0, "usd": 0,
        "artifact": {k: manifest[k] for k in ("material_sha256", "converter_version", "span_count", "outline_count",
                                              "spans_sha256") if k in manifest},
        "index": {"windows": windows, "seed_s": round(seeded_s), "embed_job_s": round(indexed_s),
                  "embed_model": params.MODEL_ID},
        "policy_version": version, "budget": BUDGET, "prompt_bytes_max": tutor_params.PROMPT_BYTES_MAX,
        "summary": summary, "questions": records,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("questions", "measure"))
    ap.add_argument("--art", type=Path)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--p1", type=Path, help="a P1 bench run file: only each record's id and grounded flag are read")
    a = ap.parse_args()
    a.work.mkdir(parents=True, exist_ok=True)
    if a.step == "questions":
        (a.work / "questions.json").write_text(json.dumps(questions(), ensure_ascii=False), encoding="utf-8")
        return
    p1: dict[str, bool] = {}
    if a.p1 is not None:
        p1 = {str(r["id"]): bool(r["grounded"]) for r in json.loads(a.p1.read_text())["records"]}
    result = asyncio.run(measure(a.art, a.work, p1))
    a.out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], indent=1))


main()

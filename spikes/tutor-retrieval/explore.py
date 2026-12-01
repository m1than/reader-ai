"""Spike tutor-retrieval, exploratory pass (numpy only, no database, no model, $0): where each question's first gold
span ranks under the shipped dense score (each span's best window, FR-SEARCH-3 windows), and gold-page recall in
the top N spans for query/score variants that need no model. It approximates find's candidate list only (no
lexeme objective, no budget); screen.py measures the shipped find. Prints counts and question ids only.

    cd server && uv run python ../spikes/tutor-retrieval/explore.py --art <artifact> --work <m1 work>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "server" / "src"))
from reader.search.chunking import windows  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--art", type=Path, required=True)
ap.add_argument("--work", type=Path, required=True)
a = ap.parse_args()


def sha(t: str) -> str:
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


keys = json.loads((a.work / "keys.json").read_text())
V = np.frombuffer((a.work / "vectors.f32").read_bytes(), dtype="<f4").reshape(len(keys), 1024)
row = {k: i for i, k in enumerate(keys)}
spans = [json.loads(line) for line in (a.art / "spans.jsonl").open(encoding="utf-8")]
qs = json.loads((a.work / "questions.json").read_text(encoding="utf-8"))
n = len(spans)
win_span_l, win_row = [], []
for i, s in enumerate(spans):
    for w in windows(s["text"], 1200, 200, 80):
        win_span_l.append(i)
        win_row.append(row[sha(w.passage)])
win_span = np.array(win_span_l)
WV = V[win_row].astype(np.float64)
has = np.zeros(n, bool)
has[win_span] = True
SV = np.zeros((n, 1024))
for j in range(len(win_span) - 1, -1, -1):
    SV[win_span[j]] = WV[j]  # a span's vector: its first window
page = np.array([int(s["page"]) for s in spans])
kind = [s["kind"] for s in spans]
sec = np.full(n, -1)
cur = -1
for i in range(n):  # a span's section title: the last heading span before it
    if kind[i] == "heading" and has[i]:
        cur = i
    sec[i] = cur
prev = np.r_[-1, np.arange(n - 1)]
nxt = np.r_[np.arange(1, n), -1]


def dense(qv: np.ndarray) -> np.ndarray:
    best = np.full(n, -9.0)
    np.maximum.at(best, win_span, WV @ qv)
    return best


def qvec(q: dict) -> np.ndarray:
    return V[row[sha(q["question"])]].astype(np.float64)


print("== rank of the first gold span / gold page under dense, and the nearest top-50 page's distance")
for q in qs:
    s = dense(qvec(q))
    order = np.argsort(-s)
    gold = set(q["gold_pages"])
    r = next(k for k, i in enumerate(order) if page[i] in gold)
    pbest: dict[int, float] = {}
    for i in order:
        pbest.setdefault(int(page[i]), float(s[i]))
    pr = next(k for k, p in enumerate(sorted(pbest, key=lambda p: -pbest[p])) if p in gold)
    near = min(abs(int(page[i]) - g) for i in order[:50] for g in gold)
    print(q["id"], "span_rank", r, "page_rank", pr, "top50_page_distance", near)


def run(name: str, fn: Callable[[np.ndarray], np.ndarray], ns: tuple[int, ...] = (25, 45, 50, 100)) -> None:
    hits = {k: 0 for k in ns}
    miss: list[str] = []
    for q in qs:
        order = np.argsort(-fn(qvec(q)))
        gold = set(q["gold_pages"])
        for k in ns:
            ok = any(page[i] in gold for i in order[:k])
            hits[k] += ok
            if k == 45 and not ok:
                miss.append(q["id"])
    print(f"{name:32s}", " ".join(f"@{k}:{hits[k]}" for k in ns), "miss@45", miss)


def prf(m: int, w: float) -> Callable[[np.ndarray], np.ndarray]:
    def f(qv: np.ndarray) -> np.ndarray:
        top = np.argsort(-dense(qv))[:m]
        q2 = qv + w * SV[top].mean(0)
        return dense(q2 / np.linalg.norm(q2))
    return f


def title_prior(g: float) -> Callable[[np.ndarray], np.ndarray]:
    return lambda qv: dense(qv) + g * np.where(sec >= 0, SV[np.maximum(sec, 0)] @ qv, 0.0)


def neighbour(e: float) -> Callable[[np.ndarray], np.ndarray]:
    def f(qv: np.ndarray) -> np.ndarray:
        s = dense(qv)
        sp = np.where(prev >= 0, s[np.maximum(prev, 0)], -9)
        sn = np.where(nxt >= 0, s[np.minimum(nxt, n - 1)], -9)
        return s + e * np.maximum(np.maximum(sp, sn), 0)
    return f


def page_mean(d: float) -> Callable[[np.ndarray], np.ndarray]:
    def f(qv: np.ndarray) -> np.ndarray:
        s = dense(qv)
        by: dict[int, list[float]] = {}
        for i in np.argsort(-s)[:3000]:
            by.setdefault(int(page[i]), []).append(float(s[i]))
        ps = {p: float(np.mean(v[:3])) for p, v in by.items()}
        return s + d * np.array([ps.get(int(p), 0.0) for p in page])
    return f


print("== gold-page recall in the top N spans")
run("dense", dense)
for m in (3, 5, 10, 20):
    for w in (0.3, 0.6, 1.0):
        run(f"prf m{m} a{w}", prf(m, w))
for g in (0.2, 0.4, 0.7, 1.0):
    run(f"section title prior g{g}", title_prior(g))
for e in (0.2, 0.4, 0.7):
    run(f"neighbour smooth e{e}", neighbour(e))
for d in (0.3, 0.6, 1.0):
    run(f"page top-3 mean d{d}", page_mean(d))


def cut(t: str, m: int = 2000) -> str:
    b = t.encode("utf-8")
    return b[:m].decode("utf-8", "ignore") if len(b) > m else t


size = np.array([len(json.dumps(cut(s["text"]), ensure_ascii=False).encode("utf-8")) + 30 for s in spans])
print("== dense order filled to a byte cap (about the sources' JSON), optional per-page cap and per-span cut")
for cap in (14_747, 21_000):
    for per_page in (None, 2, 1):
        for cut_to in (None, 600, 300):
            hit, miss, counts = 0, [], []
            for q in qs:
                taken, used, on = [], 0, {}
                for i in np.argsort(-dense(qvec(q))):
                    if not has[i] or (per_page is not None and on.get(page[i], 0) >= per_page):
                        continue
                    b = size[i] if cut_to is None else min(size[i], cut_to + 30)
                    if used + b > cap:
                        break
                    taken.append(i)
                    used += b
                    on[page[i]] = on.get(page[i], 0) + 1
                counts.append(len(taken))
                if any(page[i] in set(q["gold_pages"]) for i in taken):
                    hit += 1
                else:
                    miss.append(q["id"])
            print(f"cap {cap} per_page {per_page} cut {cut_to}: gold {hit}/40, spans {np.mean(counts):.1f}", miss)

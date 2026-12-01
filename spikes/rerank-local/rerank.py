"""Spike rerank-local, the reranker (host, no repository import). run.sh starts it as

    uv run --no-project --python 3.13 --with sentence-transformers==S --with torch==T \
        python -I spikes/rerank-local/rerank.py DUMP OUT [--device mps|cpu] [--threads N] [--limit N]

DUMP is dump_driver.py's private file (book text, outside the repository). For every question it scores
(question, candidate) pairs with BAAI/bge-reranker-v2-m3 (Apache-2.0, pinned REVISION, local files only:
the model is downloaded once from Hugging Face before the run; no text leaves the machine) for each input
(`plain`: the span text; `prefixed`: the embedded prefix + newline + span text, the bge-m3 vectors' input)
and each DEPTH, one timed `predict` call per (question, input, depth) after a warm-up on the first question.

Writes OUT/scores-<device>.jsonl: per call the question id, input, depth, seconds and the scores aligned with
the dump's candidate order. Ids, floats and seconds only; never a question, span or prefix text.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path
from typing import Any

MODEL = "BAAI/bge-reranker-v2-m3"
REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
DEPTHS = (100, 200)
INPUTS = ("plain", "prefixed")
MAX_LENGTH = 512  # tokens per pair; longer pairs are truncated (the model card's example length)
BATCH = 32


def pairs(question: str, ids: list[str], rows: dict[str, dict[str, Any]], how: str) -> list[tuple[str, str]]:
    out = []
    for i in ids:
        row = rows[i]
        body = row["text"] if how == "plain" or not row["prefix"] else row["prefix"] + "\n" + row["text"]
        out.append((question, body))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dump", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--questions", type=Path, required=True, help="http_find.py --questions-json output")
    ap.add_argument("--device", default="mps")
    ap.add_argument("--threads", type=int, default=0, help="torch CPU threads (0: torch's default)")
    ap.add_argument("--limit", type=int, default=0, help="score only the first N questions (latency sample)")
    ap.add_argument("--batch", type=int, default=BATCH)
    a = ap.parse_args()

    import torch
    from sentence_transformers import CrossEncoder

    if a.threads:
        torch.set_num_threads(a.threads)
    half = a.device == "mps"
    model = CrossEncoder(MODEL, revision=REVISION, max_length=MAX_LENGTH, device=a.device,
                         local_files_only=True,
                         model_kwargs={"torch_dtype": torch.float16 if half else torch.float32})
    text = {q["id"]: q["question"] for qs in json.loads(a.questions.read_text("utf-8"))["sets"].values()
            for q in qs}
    rows: dict[str, dict[str, Any]] = {}
    cands: list[dict[str, Any]] = []
    for line in a.dump.read_text("utf-8").splitlines():
        r = json.loads(line)
        if r["kind"] == "row":
            rows[r["locator"]] = r
        elif r["kind"] == "cands":
            cands.append(r)
    if a.limit:
        cands = cands[: a.limit]
    path = a.out / f"scores-{a.device}.jsonl"
    with path.open("w", encoding="utf-8") as sink:
        sink.write(json.dumps({"kind": "start", "model": MODEL, "revision": REVISION, "device": a.device,
                               "fp16": half, "threads": torch.get_num_threads(), "max_length": MAX_LENGTH,
                               "batch": a.batch, "torch": torch.__version__, "machine": platform.machine(),
                               "questions": len(cands)}) + "\n")
        warm = pairs(text[cands[0]["qid"]], cands[0]["ids"][: a.batch], rows, "plain")
        model.predict(warm, batch_size=a.batch)
        for c in cands:
            for how in INPUTS:
                for depth in DEPTHS:
                    ids = c["ids"][:depth]
                    batch = pairs(text[c["qid"]], ids, rows, how)
                    if a.device == "mps":
                        torch.mps.synchronize()
                    started = time.perf_counter()
                    scores = model.predict(batch, batch_size=a.batch, show_progress_bar=False)
                    seconds = time.perf_counter() - started
                    lens = [len(x) for x in model.tokenizer([p[0] for p in batch], [p[1] for p in batch],
                                                            truncation=False)["input_ids"]]
                    sink.write(json.dumps({"kind": "scores", "set": c["set"], "qid": c["qid"], "input": how,
                                           "depth": depth, "n": len(ids), "s": round(seconds, 4),
                                           "tokens_mean": round(sum(lens) / len(lens), 1),
                                           "truncated": sum(x > MAX_LENGTH for x in lens),
                                           "scores": [round(float(x), 5) for x in scores]}) + "\n")
            sink.flush()
    print(json.dumps({"rerank": str(path), "questions": len(cands)}), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

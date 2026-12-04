"""Spike lesson-dataset: the owner's compiled lessons as a private, deterministic JSONL dataset.

Run by spikes/lesson-dataset/run.sh through the server environment (`uv run --project server`). README.md
holds the record schema and the privacy rules. Spends nothing: read-only GET routes, no model call.

Privacy (the pilot book is copyrighted; README "Privacy rules"):
  - Records are written only under OUT: outside the repository, owned by this user, mode 0700, empty. Each
    file is created 0600 with O_EXCL.
  - stdout carries counts and fixed step names only. An HTTP failure prints the route template and the status
    code, never a body or an id; an exception prints its class name, never its message.
  - Session: the one-row owner session of e2e/live/lib/plan_live.py (only the token's sha256 reaches the
    database), deleted by its id hash afterwards, also on failure. The token lives in this process only.

--selftest runs the same transform over the synthetic fixture lesson F01 (committed, no book text); no stack.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import stat
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Final

from ruamel.yaml import YAML

Record = dict[str, Any]
Files = dict[str, list[Record]]

REPO: Final = Path(__file__).resolve().parents[2]
SCHEMA_VERSION: Final = 1
FIXTURE: Final = REPO / "server" / "src" / "reader" / "lessons" / "fixtures" / "F01.ipynb"
BENCH: Final = REPO / "spikes" / "embeddings-local" / "questions-v2.yaml"

# Cell kind -> the thinking it asks of the learner. `route` (where to read) and `notes` (the learner's own
# notes) ask for none and are not moments. `check` is ADR-0041's future kind, kept if a lesson has it.
MOMENT_TYPE: Final = {
    "diagnostic": "pretest",
    "explain": "explanation",
    "tradeoff": "decision",
    "lab": "computation",
    "recall": "retrieval",
    "erratum": "correction",
    "changed": "update",
    "open": "open_question",
    "check": "check",
}
# Revision stages that mean the pipeline compiled the lesson (provenance.stage minus template and fixture).
COMPILED_STAGES: Final = frozenset(
    {"draft", "rules", "fact_check", "lab_verification", "adversarial_review", "revise", "findings", "revert"}
)
LOCATOR: Final = re.compile(r"^spn:([0-9a-f]{64}):p([1-9][0-9]{0,4}):")
CON_ID: Final = re.compile(r"^con:[a-z0-9]+(?:-[a-z0-9]+)*$")  # SRV-KB FR-KB-1
LIST_ITEM: Final = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S", re.MULTILINE)
SESSION_TTL_MIN: Final = 30  # the owner session row's expiry if the DELETE never runs (SIGKILL)
TUTOR_HISTORY_MAX: Final = 50  # SRV-TUTOR params.HISTORY_MAX: GET …/questions returns at most this many
DIAGRAM_SLOT: Final ={"kind": None, "wanted": None, "spec": None, "labelled_by": None, "label_version": None}


# ------------------------------------------------------------------------------------------- pure transform


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def source_text(cell: Mapping[str, Any]) -> str:
    src = cell.get("source", "")
    return "".join(src) if isinstance(src, list) else str(src)


def refs_of(reader: Mapping[str, Any]) -> list[Record]:
    """Every source reference in a cell's metadata (route source_refs, citations of the cell and its claims,
    an erratum's source_ref, a lab's reference span) as {material_sha256, page, span, quote_sha256}.
    URL citations are counted by url_count, not listed."""
    raw: list[Mapping[str, Any]] = []
    raw += reader.get("source_refs") or []
    raw += reader.get("citations") or []
    for claim in reader.get("claims") or []:
        raw += claim.get("citations") or []
    if isinstance(reader.get("source_ref"), Mapping):
        raw.append(reader["source_ref"])
    if isinstance(reader.get("reference"), Mapping) and reader["reference"].get("span"):
        raw.append(reader["reference"])
    out: list[Record] = []
    for r in raw:
        if "url" in r:
            continue
        span = r.get("span")
        material, page = r.get("material_sha256"), r.get("page")
        m = LOCATOR.match(span) if isinstance(span, str) else None
        if m:
            material = material or m.group(1)
            page = page or int(m.group(2))
        elif isinstance(span, str) and ":" in span and material is None and not span.startswith("spn:"):
            material = span.split(":", 1)[0]  # legacy `<material_sha256>:<seq>`: no page
        out.append({"material_sha256": material, "page": page, "span": span,
                    "quote_sha256": r.get("quote_sha256")})
    return out


def url_count(reader: Mapping[str, Any]) -> int:
    cits = list(reader.get("citations") or [])
    for claim in reader.get("claims") or []:
        cits += claim.get("citations") or []
    return sum(1 for c in cits if "url" in c)


def pages_of(refs: Iterable[Mapping[str, Any]]) -> list[int]:
    return sorted({r["page"] for r in refs if isinstance(r.get("page"), int)})


def named_concepts(value: Any) -> list[str]:
    return sorted({c for c in value or [] if isinstance(c, str) and CON_ID.match(c)})


def concept_keys(lesson_id: str, reader: Mapping[str, Any]) -> list[str]:
    """SRV-KB `con:` ids when the cell names them (ADR-0041's future `concepts`), else lesson-local keys from
    the cell's sectors: `loc:<lesson_id>:<sector>` (the lesson id, so keys stay unique across courses)."""
    return named_concepts(reader.get("concepts")) or sorted(
        f"loc:{lesson_id}:{s}" for s in reader.get("sectors") or []
    )


def concept_status(concepts: list[str]) -> str:
    if not concepts:
        return "none"
    return "srv_kb" if all(c.startswith("con:") for c in concepts) else "lesson_local"


def diagram_hints(kind: str, reader: Mapping[str, Any], text: str) -> list[str]:
    """Deterministic reasons a moment may want a diagram. Hints only: the diagram kind needs a labeller."""
    hints: list[str] = []
    if kind == "tradeoff" and len(reader.get("options") or []) >= 2:
        hints.append("options>=2")
    if kind == "lab":
        hints.append("lab")
    if kind == "explain" and len(reader.get("claims") or []) >= 3:
        hints.append("claims>=3")
    if kind == "diagnostic" and len(reader.get("routes") or {}) >= 2:
        hints.append("routes>=2")
    if len(LIST_ITEM.findall(text)) >= 3:
        hints.append("list_items>=3")
    return hints


def _item(moment_id: str, suffix: str, role: str, source_kind: str, prompt: str, answer: Any,
          concepts: list[str], pages: list[int], routes_to: Mapping[str, list[str]] | None = None) -> Record:
    if answer is None:
        status = "missing"
    elif isinstance(answer, Mapping) and answer.get("type") == "self":
        status = "self"
    else:
        status = "present"
    return {"schema": SCHEMA_VERSION, "item_id": f"{moment_id}#{suffix}", "moment_id": moment_id,
            "role": role, "source_kind": source_kind, "prompt": prompt, "answer": answer,
            "answer_status": status, "concepts": concepts, "concept_status": concept_status(concepts),
            "pages": pages, "routes_to": dict(routes_to or {})}


def items_of(moment_id: str, kind: str, reader: Mapping[str, Any], text: str, concepts: list[str],
             pages: list[int]) -> list[Record]:
    """Question and check items in ADR-0041's shape, as far as lesson format 1 holds them.

    Diagnostic questions are pretest items without an answer key (format 1 has none); a recall card is a
    `self` item keyed by its back; an open question has no key. ADR-0041 `check` items, if any, are kept."""
    if kind == "diagnostic":
        routes = reader.get("routes") or {}
        qids = [str(q["id"]) for q in reader.get("questions") or []]
        # routes keyed `<question id>-<answer>` -> cell ids (F01's convention); each key goes to the longest
        # question id it starts with, so ids that contain `-` cannot claim the same key twice
        owner = {k: max((q for q in qids if k.startswith(f"{q}-")), key=len, default=None) for k in routes}
        out = []
        for q in reader.get("questions") or []:
            qid = str(q["id"])
            to = {k[len(qid) + 1:]: list(v) for k, v in sorted(routes.items()) if owner[k] == qid}
            out.append(_item(moment_id, qid, "pretest", "diagnostic_question", str(q.get("text", "")),
                             q.get("answer"), named_concepts(q.get("concepts")) or concepts, pages, to))
        return out
    if kind == "recall":
        key = {"type": "self", "key": str(reader.get("back", ""))}
        return [_item(moment_id, "card", "recall", "recall_card", str(reader.get("front", "")), key,
                      named_concepts(reader.get("concepts")) or concepts, pages)]
    if kind == "open":
        prompt = str((reader.get("finding") or {}).get("text") or text)
        return [_item(moment_id, "open", "open", "open_question", prompt, None, concepts, pages)]
    if kind == "check":
        return [_item(moment_id, str(q.get("id", i)), "check", "check_item", str(q.get("text", "")),
                      q.get("answer"), named_concepts(q.get("concepts")) or concepts, pages)
                for i, q in enumerate(reader.get("items") or [])]
    return []


def transform(lesson: Mapping[str, Any], nb: Mapping[str, Any]) -> Files:
    """One lesson row (GET /api/lessons plus `stages`, `lesson_key`) and its notebook -> records by file stem.
    Pure and deterministic."""
    lid, key = str(lesson["lesson_id"]), str(lesson["lesson_key"])
    moments: list[Record] = []
    items: list[Record] = []
    claims: list[Record] = []
    kinds: Counter[str] = Counter()
    lesson_refs: list[Record] = []
    for index, cell in enumerate(nb.get("cells") or []):
        reader = (cell.get("metadata") or {}).get("reader") or {}
        kind = str(reader.get("kind", "none"))
        kinds[kind] += 1
        refs = refs_of(reader)
        lesson_refs += refs
        if kind not in MOMENT_TYPE:
            continue
        text = source_text(cell)
        cell_id = str(cell.get("id") or f"cell-{index}")
        mid = f"{lid}/{cell_id}"
        concepts = concept_keys(lid, reader)
        pages = pages_of(refs)
        cell_items = items_of(mid, kind, reader, text, concepts, pages)
        items += cell_items
        for claim in reader.get("claims") or []:
            cits = {"citations": claim.get("citations") or []}
            crefs = refs_of(cits)
            claims.append({"schema": SCHEMA_VERSION, "claim_id": f"{mid}#{claim['id']}", "moment_id": mid,
                           "lesson_id": lid, "text": claim.get("text", ""),
                           "credibility": claim.get("credibility"), "pages": pages_of(crefs), "refs": crefs,
                           "url_citations": url_count(cits)})
        hints = diagram_hints(kind, reader, text)
        features = {k: len(reader.get(k) or []) for k in ("claims", "options", "asserts", "questions")}
        # route keys no `<question id>-<answer>` prefix claimed (the convention is F01's, not the schema's)
        features["routes"] = len(reader.get("routes") or {})
        features["routes_unmatched"] = features["routes"] - sum(len(i["routes_to"]) for i in cell_items)
        moments.append({
            "schema": SCHEMA_VERSION, "moment_id": mid, "lesson_id": lid, "lesson_key": key,
            "cell_id": cell_id, "cell_index": index, "cell_type": cell.get("cell_type"), "kind": kind,
            "moment_type": MOMENT_TYPE[kind],
            "provenance_stage": (reader.get("provenance") or {}).get("stage"),
            "sectors": list(reader.get("sectors") or []), "concepts": concepts,
            "concept_status": concept_status(concepts),
            "source": {"pages": pages, "refs": refs, "url_citations": url_count(reader)},
            "content": {"text": text, "chars": len(text), "sha256": sha256_text(text)},
            "reader": dict(reader),
            "features": features | {"list_items": len(LIST_ITEM.findall(text)), "chars": len(text)},
            "item_ids": [i["item_id"] for i in cell_items],
            "diagram": {"candidate": bool(hints), "hints": hints, **DIAGRAM_SLOT},
        })
    concept_rows: dict[str, Record] = {}
    for rec, ids_field in [(m, "moment_ids") for m in moments] + [(i, "item_ids") for i in items]:
        for c in rec["concepts"]:
            local = not c.startswith("con:")
            row = concept_rows.setdefault(c, {
                "schema": SCHEMA_VERSION, "concept_key": c, "lesson_id": lid,
                "status": concept_status([c]), "con_id": None if local else c,
                "sector": c.rsplit(":", 1)[1] if local else None,
                "moment_ids": [], "item_ids": [], "pages": set(),
            })
            row[ids_field].append(rec["moment_id"] if ids_field == "moment_ids" else rec["item_id"])
            row["pages"].update(rec["pages"] if ids_field == "item_ids" else rec["source"]["pages"])
    title = str(lesson.get("title") or "")
    meta = (nb.get("metadata") or {}).get("reader") or {}
    lesson_row = {
        "schema": SCHEMA_VERSION, "lesson_id": lid, "lesson_key": key, "course_id": lesson["course_id"],
        "ordinal": lesson["ordinal"], "revision_sha256": lesson["latest_sha256"],
        "revision_stages": list(lesson.get("stages") or []), "title_sha256": sha256_text(title),
        "title_chars": len(title), "lesson_format": meta.get("lesson_format"),
        "teaches": named_concepts(meta.get("teaches")),
        "cell_count": len(nb.get("cells") or []), "kinds": dict(sorted(kinds.items())),
        "material_sha256": sorted({r["material_sha256"] for r in lesson_refs if r.get("material_sha256")}),
        "pages": pages_of(lesson_refs), "moment_ids": [m["moment_id"] for m in moments],
        "concept_keys": sorted(concept_rows),
    }
    return {"lessons": [lesson_row], "moments": moments, "items": items, "claims": claims,
            "concepts": [r | {"pages": sorted(r["pages"])} for _, r in sorted(concept_rows.items())]}


def bench_links(lessons: list[Record], bench: Mapping[str, Any]) -> list[Record]:
    """questions-v2 (committed, the agent's own wording) linked to every lesson whose cited pages meet its
    gold pages in the same material."""
    material = bench.get("source_sha256")
    rows = []
    for q in bench.get("questions") or []:
        gold = set(q.get("gold_pages") or [])
        hits = [{"lesson_id": les["lesson_id"], "lesson_key": les["lesson_key"],
                 "pages": sorted(gold & set(les["pages"]))}
                for les in lessons if material in les["material_sha256"] and gold & set(les["pages"])]
        rows.append({"schema": SCHEMA_VERSION, "bench": "embeddings-local/questions-v2",
                     "question_id": q["id"], "kind": q.get("kind"), "chapter": q.get("chapter"),
                     "gold_pages": sorted(gold), "question": q.get("question"), "lessons": hits,
                     "link_basis": "cited_pages"})
    return rows


def tutor_rows(lesson: Mapping[str, Any], history: list[Record], answers: Mapping[str, Mapping[str, Any]],
               moment_ids: set[str]) -> list[Record]:
    """The owner's tutor questions on one lesson, with the answer of each answered one."""
    rows = []
    for q in sorted(history, key=lambda q: (q["created_at"], q["question_id"])):
        mid = f"{lesson['lesson_id']}/{q['cell_id']}" if q.get("cell_id") else None
        a = answers.get(q["question_id"]) or {}
        rows.append({"schema": SCHEMA_VERSION, "tutor_id": q["question_id"], "lesson_id": lesson["lesson_id"],
                     "lesson_key": lesson["lesson_key"], "cell_id": q.get("cell_id"),
                     "moment_id": mid if mid in moment_ids else None, "state": q.get("state"),
                     "grounded": q.get("grounded"), "error_code": q.get("error_code"),
                     "question": q.get("question"), "answer": a.get("answer"),
                     "created_at": q.get("created_at")})
    return rows


def assemble(per_lesson: list[Files], tutor: list[Record], bench: Mapping[str, Any] | None) -> Files:
    files: Files = {"lessons": [], "moments": [], "items": [], "claims": [], "concepts": []}
    for part in per_lesson:
        for stem, rows in part.items():
            files[stem] += rows
    files["tutor"] = tutor
    files["bench"] = bench_links(files["lessons"], bench) if bench else []
    return files


# ----------------------------------------------------------------------------------------------------- output


def check_out(out: Path) -> Path:
    """OUT exists, is inside no git checkout (any worktree or clone), is a directory owned by this user,
    mode 0700, and is empty."""
    real = out.resolve(strict=True)
    if any((d / ".git").exists() or os.path.samefile(d, REPO) for d in (real, *real.parents)):
        raise SystemExit("refused: OUT is inside a git checkout")
    st = real.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
        raise SystemExit("refused: OUT must be a directory owned by this user with mode 0700")
    if any(real.iterdir()):
        raise SystemExit("refused: OUT is not empty")
    return real


def write_private(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def dump(records: list[Record]) -> bytes:
    return b"".join(
        json.dumps(r, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
        for r in records
    )


def write_dataset(out: Path, files: Files, source: Mapping[str, Any]) -> Record:
    manifest: Record = {
        "schema": SCHEMA_VERSION, "generator": "spikes/lesson-dataset/build.py",
        "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "source": dict(source), "files": {},
    }
    for stem in sorted(files):
        data = dump(files[stem])
        write_private(out / f"{stem}.jsonl", data)
        manifest["files"][f"{stem}.jsonl"] = {"records": len(files[stem]), "bytes": len(data),
                                              "sha256": hashlib.sha256(data).hexdigest()}
    moments, items = files.get("moments", []), files.get("items", [])
    manifest["counts"] = {
        "moments_by_type": dict(sorted(Counter(m["moment_type"] for m in moments).items())),
        "diagram_candidates": sum(1 for m in moments if m["diagram"]["candidate"]),
        "items_by_role": dict(sorted(Counter(i["role"] for i in items).items())),
        "items_by_answer_status": dict(sorted(Counter(i["answer_status"] for i in items).items())),
        "concepts_by_status": dict(sorted(Counter(c["status"] for c in files.get("concepts", [])).items())),
        "moments_with_pages": sum(1 for m in moments if m["source"]["pages"]),
        "moment_chars_total": sum(m["content"]["chars"] for m in moments),
        "diagram_candidate_chars_total": sum(
            m["content"]["chars"] for m in moments if m["diagram"]["candidate"]),
        "item_prompt_chars_total": sum(len(i["prompt"]) for i in items),
        "claims": len(files.get("claims", [])),
        "route_keys_unmatched": sum(m["features"]["routes_unmatched"] for m in moments),
        "bench_questions_linked": sum(1 for b in files.get("bench", []) if b["lessons"]),
        "tutor_by_state": dict(sorted(Counter(str(t["state"]) for t in files.get("tutor", [])).items())),
    }
    body = json.dumps(manifest, sort_keys=True, indent=2) + "\n"
    write_private(out / "manifest.json", body.encode("utf-8"))
    return manifest


def print_counts(manifest: Mapping[str, Any]) -> None:
    """Counts only: record counts per file, the manifest's count fields, the integer source fields."""
    for name, f in sorted(manifest["files"].items()):
        print(f"records {name} {f['records']}")
    for k, v in sorted(manifest["counts"].items()):
        print(f"count {k} {json.dumps(v, sort_keys=True)}")
    for k, v in sorted(manifest["source"].items()):
        if isinstance(v, int) and not isinstance(v, bool):
            print(f"source {k} {v}")


# ------------------------------------------------------------------------------------------------------ fetch


def lesson_key(ordinal: Any) -> str:
    return f"L{int(ordinal):02d}"


def load_bench() -> Any:
    return YAML(typ="safe", pure=True).load(BENCH.read_text("utf-8"))


def fetch(args: argparse.Namespace, out: Path) -> tuple[Files, Record]:
    import httpx

    sys.path.insert(0, str(REPO / "e2e" / "live" / "lib"))
    from passkey_check import psql  # type: ignore[import-not-found]
    from plan_live import SESSION_COOKIE, session_sql  # type: ignore[import-not-found]
    from web_live import fetch_root  # type: ignore[import-not-found]

    root_pem = out / ".caddy-root.crt"  # Caddy's public root; removed before the dataset is written
    token = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    insert, delete = session_sql(token, SESSION_TTL_MIN)
    per_lesson: list[Files] = []
    tutor: list[Record] = []
    source: Record = {}
    deleted = False
    # The try opens before the INSERT: an interrupt or timeout after Postgres committed the row still reaches
    # the DELETE, which is by id hash and a no-op when nothing was inserted.
    try:
        if fetch_root(args.project, root_pem) is None:
            raise SystemExit("FAIL caddy root fetched")
        code, tag = psql(args.project, insert)
        if code != 0 or tag.splitlines()[-1:] != ["INSERT 0 1"]:
            raise SystemExit("FAIL owner session row created")
        print("PASS owner session row created (one row, by id hash)")
        with httpx.Client(base_url=args.url, verify=str(root_pem), timeout=60.0, trust_env=False,
                          cookies={SESSION_COOKIE: token}, headers={"Origin": args.url}) as c:

            def get(route: str, path: str) -> Any:
                """`route` is the template printed on failure; `path` carries ids and is never printed."""
                r = c.get(path)
                if r.status_code != 200:
                    raise SystemExit(f"FAIL GET {route} {r.status_code}")
                return r.json()

            if get("/api/me", "/api/me").get("role") != "owner":
                raise SystemExit("FAIL the session is the owner's")
            listed = get("/api/lessons", "/api/lessons")["lessons"]
            source["lessons_listed"] = len(listed)
            source["lessons_with_revision"] = sum(1 for r in listed if r.get("latest_sha256"))
            compiled = []
            for row in sorted(listed, key=lambda r: (r["course_id"], r["ordinal"])):
                if not row.get("latest_sha256") or (args.course and row["course_id"] != args.course):
                    continue
                detail = get("/api/lessons/{id}", f"/api/lessons/{row['lesson_id']}")
                stages: list[str] = next(
                    (v["stages"] for v in detail["revisions"] if v["sha256"] == row["latest_sha256"]), [])
                if COMPILED_STAGES & set(stages):
                    compiled.append(row | {"stages": stages, "lesson_key": lesson_key(row["ordinal"])})
            source["lessons_compiled"] = len(compiled)
            source["courses"] = len({r["course_id"] for r in compiled})
            source["revisions"] = sorted(f"{r['lesson_id']}@{r['latest_sha256']}" for r in compiled)
            for row in compiled:
                lid = row["lesson_id"]
                r = c.get(f"/api/lessons/{lid}/revisions/{row['latest_sha256']}")
                if r.status_code != 200:
                    raise SystemExit(f"FAIL GET /api/lessons/{{id}}/revisions/{{sha256}} {r.status_code}")
                if hashlib.sha256(r.content).hexdigest() != row["latest_sha256"]:
                    raise SystemExit("FAIL revision bytes match their sha256")
                part = transform(row, json.loads(r.content))
                per_lesson.append(part)
                if args.no_tutor:
                    continue
                history = get("/api/lessons/{id}/questions", f"/api/lessons/{lid}/questions")["questions"]
                source["tutor_lessons_at_history_max"] = (source.get("tutor_lessons_at_history_max", 0)
                                                          + (len(history) >= TUTOR_HISTORY_MAX))
                answers = {q["question_id"]: get("/api/lessons/{id}/questions/{qid}",
                                                 f"/api/lessons/{lid}/questions/{q['question_id']}")
                           for q in history if q.get("state") == "answered"}
                tutor += tutor_rows(row, history, answers, {m["moment_id"] for m in part["moments"]})
    finally:
        root_pem.unlink(missing_ok=True)
        try:
            code, _ = psql(args.project, delete)
            deleted = code == 0
        except Exception:  # a hung docker (TimeoutExpired): reported below, never its message
            deleted = False
        print(f"{'PASS' if deleted else 'FAIL'} owner session row deleted (by id hash)")
        del token
    if not deleted:  # the dataset is not written; the row expires by itself after SESSION_TTL_MIN
        raise SystemExit("FAIL owner session row deleted")
    return assemble(per_lesson, tutor, load_bench()), source


def selftest() -> tuple[Files, Record]:
    nb = json.loads(FIXTURE.read_text("utf-8"))
    row = {"lesson_id": "00000000-0000-0000-0000-000000000f01",
           "course_id": "00000000-0000-0000-0000-000000000000", "ordinal": 1, "title": "F01",
           "latest_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(), "stages": ["fixture"],
           "lesson_key": "F01"}
    return assemble([transform(row, nb)], [], load_bench()), {"lessons_listed": 1, "lessons_compiled": 1}


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--out", required=True, help="private dataset directory (outside the repository, 0700)")
    p.add_argument("--project", default="reader")
    p.add_argument("--url", default="https://localhost")
    p.add_argument("--course", default="", help="only this course id (default: every course)")
    p.add_argument("--no-tutor", action="store_true", help="skip the owner's tutor question history")
    p.add_argument("--selftest", action="store_true", help="transform the synthetic fixture F01; no stack")
    args = p.parse_args()
    try:
        out = check_out(Path(args.out))
        files, source = selftest() if args.selftest else fetch(args, out)
        print_counts(write_dataset(out, files, source))
    except SystemExit:
        raise
    except KeyboardInterrupt:
        raise SystemExit("FAIL interrupted") from None
    except Exception as e:  # never the message or a traceback: either may quote a response, a path or an id
        raise SystemExit(f"FAIL {type(e).__name__}") from None
    return 0


if __name__ == "__main__":
    sys.exit(main())

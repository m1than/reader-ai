"""V.kl-live (docs/progress.yaml): the knowledge-layer checks against `reader up`, run by e2e/live/kl.sh.

Prints one `PASS name`, `FAIL name<TAB>detail`, `SKIP name<TAB>why` or `INFO {json}` line per step and ends with
`fails=N`. Details are status codes, counts, ids and timings only: never a cookie, a token, a query or card text.

Steps (zero credit: the shipped search policy has `gate.mode: never_judge`, so `find` makes no model call; a policy
with another gate mode stops the run before the first find):
1. upload: the PDF (--pdf, outside the repository; copyrighted material is never committed) goes through
   `POST /api/materials/uploads` to ready, becomes searchable (time recorded against SRV-SEARCH NFR-SEARCH-3's 60 min)
   and adds exactly one manifest entry (SRV-INGEST FR-INGEST-39); the material has one active pack. A material that
   is already imported (same sha256, or --material) is reused and the entry count is skipped;
2. find: a BIP-32 question on the owner channel (`POST /api/find`) returns cards of the material whose ids are PDF
   span locators `spn:<sha256>:p<page>:<start>-<end>` with cites carrying a locator and a quote hash;
3. remove: `DELETE /api/materials/{id}` adds one manifest entry, the material has no active pack, `find` returns no
   card of it and `POST /api/open` on its first card answers 404; a material used by courses is removed only with
   --cascade (the restore brings its courses back, FR-INGEST-31), else steps 3-4 are skipped;
4. restore: `POST /api/materials/{id}/restore` adds one manifest entry and `find` returns the same card ids in the
   same order;
5. MLflow stopped: `docker compose stop mlflow` (only when it runs), `find` still answers with the same cards, then
   `docker compose start mlflow` (also on failure) and wait for it to be healthy (ADR-0032: tracing never gates the
   app);
6. --with-eval (PAID, opt-in): the Haiku evaluation `POST /api/obs/eval` over the pinned set (--eval-set), after the
   spend cap checks: --eval-cap-usd is printed first, must not exceed docs/progress.yaml `budget.live_runs_usd`, and
   reader.yaml's `budgets.eval_usd_per_run` (the server's cap, read from --config) must be set and not above it. The
   targets of ADR-0039 B9 are read from the run's Postgres rows (reader.obs.eval.metrics): sufficiency share >= 90%
   (of --reference-sufficiency when given: the strong model's share), calls per answer median <= 3, at most 2,000
   tokens per answer, find p95 < 2.5 s; the ledger's spend for the run must stay within the cap.

Owner session: one row created for this run and deleted by its id hash afterwards (plan_live.session_sql). The live
library's psql helper reads counts and the evaluation rows; nothing is deleted except this run's session row. The
uploaded material is kept: it is the material under test. OUT/kl-results.json holds numbers and ids only.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import secrets
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from ruamel.yaml import YAML

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plan_live  # noqa: E402
from passkey_check import compose, psql  # noqa: E402
from plan_live import report, session_sql  # noqa: E402
from web_live import fetch_root  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
POLICY = REPO / "server" / "src" / "reader" / "search" / "policy" / "policy.json"
PROGRESS = REPO / "docs" / "progress.yaml"
COOKIE = "__Host-reader_session"
QUESTION = "Что такое BIP-32 и как устроены иерархические детерминированные кошельки?"
SHA = re.compile(r"^[0-9a-f]{64}$")
LOCATOR = re.compile(r"^spn:(?P<sha>[0-9a-f]{64}):p[1-9][0-9]{0,4}:(?:0|[1-9][0-9]{0,9})-(?:0|[1-9][0-9]{0,9})"
                     r"(?:#(?:0|[1-9][0-9]{0,5}))?$")
BIP32 = re.compile(r"BIP[- ]?0*32\b", re.IGNORECASE)
OWNER = "(SELECT id FROM users WHERE role = 'owner' ORDER BY created_at LIMIT 1)"
NFR_SEARCH_3_S = 3600  # SRV-SEARCH NFR-SEARCH-3: the full-pilot embed within 60 min (re-measured on spans here)
FIND_P95_MS = 2500  # ADR-0039 B9
TOKENS_MAX = 2000  # ADR-0039 B9: at most 2,000 tokens per answer
CALLS_MEDIAN_MAX = 3  # ADR-0039 B9
SUFFICIENCY_SHARE = 0.9  # ADR-0039 B9: 90% (of the strong model's when --reference-sufficiency is given)


def skip(name: str, why: str) -> None:
    print(f"SKIP {name}\t{why}", flush=True)


def info(obj: Any) -> None:
    print(f"INFO {json.dumps(obj)}", flush=True)


def rows(project: str, sql: str) -> list[list[str]] | None:
    code, out = psql(project, sql)
    return None if code != 0 else [line.split("|") for line in out.splitlines() if line]


def entries(project: str) -> int | None:
    got = rows(project, f"SELECT count(*) FROM manifest_entries WHERE owner_id = {OWNER};")
    return int(got[0][0]) if got and got[0][0].isdigit() else None


def one_more(before: int | None, after: int | None) -> bool:
    """Exactly one manifest entry was appended (P4: one change, one entry)."""
    return before is not None and after is not None and after - before == 1


def find(c: httpx.Client, q: str = QUESTION) -> tuple[int, dict[str, Any], float]:
    t0 = time.monotonic()
    r = c.post("/api/find", json={"q": q})
    ms = round((time.monotonic() - t0) * 1000, 1)
    return r.status_code, (r.json() if r.status_code == 200 else {"error": r.text[:80]}), ms


def mine(body: dict[str, Any], sha: str) -> list[str]:
    return [card["id"] for card in body.get("cards", []) if str(card.get("id", "")).startswith(f"spn:{sha}:")]


def wait_cards(c: httpx.Client, sha: str, limit_s: float) -> tuple[list[str], float | None]:
    """Poll `find` until it returns a card of the material; (ids, seconds) or ([], None)."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit_s:
        status, body, _ = find(c)
        if status == 200 and (ids := mine(body, sha)):
            return ids, round(time.monotonic() - t0, 1)
        time.sleep(10)
    return [], None


def material(c: httpx.Client, *, sha: str | None = None, mid: str | None = None) -> dict[str, Any] | None:
    listed = c.get("/api/materials").json().get("materials", [])
    return next((m for m in listed if (sha and m.get("sha256") == sha) or (mid and m.get("id") == mid)), None)


def active_packs(c: httpx.Client, mid: str) -> list[dict[str, Any]] | None:
    r = c.get(f"/api/materials/{mid}/packs")
    return [p for p in r.json().get("packs", []) if p.get("active")] if r.status_code == 200 else None


def step_upload(c: httpx.Client, a: argparse.Namespace, res: dict[str, Any]) -> dict[str, Any] | None:
    if a.material:
        found = material(c, mid=a.material)
        report("upload: --material is listed", found is not None, a.material)
        skip("upload: one manifest entry (FR-INGEST-39)", "--material reuses an imported material")
        return found
    pdf = Path(a.pdf)
    body = pdf.read_bytes()
    sha = hashlib.sha256(body).hexdigest()
    res["material_sha256"] = sha
    found = material(c, sha=sha)
    if found is not None:
        del body
        skip("upload: one manifest entry (FR-INGEST-39)", "this PDF is imported already; reused")
        return found
    before = entries(a.project)
    converter = c.get("/api/materials/converter").json()
    if not report("upload: the converter is online", converter.get("state") == "online", str(converter.get("state"))):
        return None
    t0 = time.monotonic()
    r = c.post("/api/materials/uploads", params={"language": a.language}, content=body, timeout=900,
               headers={"Content-Type": "application/pdf", "X-Reader-Filename": pdf.name})
    del body
    if not report("upload: the PDF is accepted (201)", r.status_code == 201, str(r.status_code)):
        return None
    uid = r.json()["id"]
    res["upload_id"] = uid
    state, deadline = "queued", time.monotonic() + a.ready_wait_s
    while state not in ("ready", "failed") and time.monotonic() < deadline:
        time.sleep(15)
        got = c.get(f"/api/materials/uploads/{uid}")
        state = got.json().get("state", "?") if got.status_code == 200 else "?"
    res["seconds_to_ready"] = round(time.monotonic() - t0, 1)
    if not report("upload: the upload reaches ready", state == "ready", state):
        return None
    ids, seconds = wait_cards(c, sha, a.index_wait_s)
    res["seconds_ready_to_searchable"] = seconds
    report("upload: find returns cards of the material", bool(ids), f"none within {a.index_wait_s:.0f} s")
    if seconds is not None:
        report(f"upload: searchable within {NFR_SEARCH_3_S} s of ready (NFR-SEARCH-3)", seconds <= NFR_SEARCH_3_S,
               f"{seconds} s")
    after = entries(a.project)
    res["manifest_entries_before_after_upload"] = [before, after]
    report("upload: one manifest entry (FR-INGEST-39)", one_more(before, after), f"{before} -> {after}")
    return material(c, sha=sha)


def step_find(c: httpx.Client, sha: str, res: dict[str, Any]) -> list[str]:
    status, body, ms = find(c)
    res["find_ms"] = ms
    if not report("find: POST /api/find answers 200", status == 200, str(status)):
        return []
    report("find: no judge ran (zero credit)", body.get("judge_ran") is False, str(body.get("judge_skip")))
    ids = mine(body, sha)
    res["bip32_cards"] = len(ids)
    res["bip32_card_ids"] = ids
    report("find: the BIP-32 question returns cards of the material", bool(ids), f"{len(body.get('cards', []))} cards")
    cards = [card for card in body.get("cards", []) if card.get("id") in ids]
    located = all(LOCATOR.fullmatch(card["id"]) and card.get("cite") and all(
        LOCATOR.fullmatch(str(ci.get("spn", ""))) and SHA.fullmatch(str(ci.get("quote_sha256", "")))
        for ci in card["cite"]) for card in cards)
    report("find: every card id and cite is a PDF span locator with a quote hash", bool(cards) and located)
    # The text is read here, in memory, and never printed.
    report("find: a returned card names BIP-32", any(BIP32.search(card.get("text", "")) for card in cards))
    return ids


def step_remove_restore(c: httpx.Client, a: argparse.Namespace, m: dict[str, Any], ids: list[str],
                        res: dict[str, Any]) -> None:
    sha, mid = m["sha256"], m["id"]
    courses = m.get("courses") or []
    if courses and not a.cascade:
        for name in ("remove: search no longer sees the material", "restore: the same cards"):
            skip(name, f"{len(courses)} course(s) use the material; rerun with --cascade (the restore brings them back)")
        return
    if not ids:
        skip("remove: search no longer sees the material", "no card of the material to compare")
        return
    before = entries(a.project)
    r = c.request("DELETE", f"/api/materials/{mid}", json={"confirm": m["title"], "cascade": bool(courses)})
    if not report("remove: DELETE /api/materials/{id} answers 200", r.status_code == 200, str(r.status_code)):
        return
    try:
        after = entries(a.project)
        report("remove: one manifest entry", one_more(before, after), f"{before} -> {after}")
        report("remove: the material has no active pack", active_packs(c, mid) == [])
        status, body, _ = find(c)
        report("remove: search no longer sees the material", status == 200 and not mine(body, sha), str(status))
        opened = c.post("/api/open", json={"id": ids[0]})
        report("remove: open on its span answers 404", opened.status_code == 404, str(opened.status_code))
    finally:
        before = entries(a.project)
        r = c.post(f"/api/materials/{mid}/restore", json={})
        restored = report("restore: POST /api/materials/{id}/restore answers 200", r.status_code == 200,
                          str(r.status_code))
    if not restored:
        return
    after = entries(a.project)
    report("restore: one manifest entry", one_more(before, after), f"{before} -> {after}")
    again, seconds = wait_cards(c, sha, 600)
    res["seconds_restore_to_searchable"] = seconds
    report("restore: the same cards in the same order", again == ids, f"{len(again)} vs {len(ids)} cards")


def step_mlflow_stopped(c: httpx.Client, a: argparse.Namespace, sha: str, ids: list[str],
                        res: dict[str, Any]) -> None:
    name = "mlflow stopped: search still answers"
    running = compose(a.project, "ps", "--status", "running", "-q", "mlflow").stdout.decode().strip()
    if not running:
        skip(name, "mlflow is not running (the observability profile is off)")
        return
    try:
        stopped = compose(a.project, "stop", "mlflow", timeout=180).returncode == 0
        if report("mlflow stopped: docker compose stop mlflow", stopped):
            status, body, ms = find(c)
            res["find_ms_mlflow_stopped"] = ms
            report(name, status == 200 and mine(body, sha) == ids, f"{status}, {len(mine(body, sha))} cards")
    finally:
        started = compose(a.project, "start", "mlflow", timeout=180).returncode == 0
        health, deadline = "", time.monotonic() + 240
        while started and health != "healthy" and time.monotonic() < deadline:
            time.sleep(5)
            health = compose(a.project, "ps", "--format", "{{.Health}}", "mlflow").stdout.decode().strip()
        report("mlflow stopped: started again and healthy", health == "healthy", health or "not started")


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def eval_caps(a: argparse.Namespace) -> bool:
    """The paid step's caps, checked before any request."""
    yaml = YAML(typ="safe")
    live = _number(((yaml.load(PROGRESS.read_text(encoding="utf-8")) or {}).get("budget") or {}).get("live_runs_usd"))
    config = yaml.load(Path(a.config).read_text(encoding="utf-8")) or {}
    server = _number((config.get("budgets") or {}).get("eval_usd_per_run"))
    info({"paid_step": "haiku evaluation", "spend_cap_usd": a.eval_cap_usd, "server_cap_usd": server,
          "live_runs_usd": live})
    ok = report("eval: --eval-cap-usd is within docs/progress.yaml budget.live_runs_usd",
                live is not None and 0 < a.eval_cap_usd <= live, f"{a.eval_cap_usd} > {live}")
    return report("eval: reader.yaml budgets.eval_usd_per_run is set and within --eval-cap-usd",
                  server is not None and 0 < server <= a.eval_cap_usd, f"{server}") and ok


def step_eval(c: httpx.Client, a: argparse.Namespace, res: dict[str, Any]) -> None:
    from reader.obs import eval as evaluation

    set_text = Path(a.eval_set).read_text(encoding="utf-8")
    r = c.post("/api/obs/eval", json={"set": set_text, "budget_profile": a.eval_profile})
    code = r.json().get("error", "") if r.status_code != 202 else ""
    if not report("eval: POST /api/obs/eval is accepted (202)", r.status_code == 202, f"{r.status_code} {code}"):
        return
    eid = r.json()["eval_id"]
    if not re.fullmatch(r"[0-9a-f-]{36}", eid):
        report("eval: the eval id is a uuid", False)
        return
    res["eval_id"] = eid
    state, deadline = "queued", time.monotonic() + a.eval_wait_s
    while state in ("queued", "running") and time.monotonic() < deadline:
        time.sleep(15)
        got = rows(a.project, f"SELECT state FROM obs_eval_runs WHERE id = '{eid}';")
        state = got[0][0] if got else "?"
    res["eval_state"] = state
    report("eval: the run ends done", state == "done", state)
    recs = rows(a.project, "SELECT record_id, coalesce(find_ms::text, ''), tokens, coalesce(judge_ran::text, ''),"
                           " coalesce(gate, ''), state, skipped_not_entitled, invalid_outputs"
                           f" FROM obs_eval_records WHERE eval_id = '{eid}';") or []
    doc = YAML(typ="safe").load(set_text)
    records = [evaluation.RecordRow(evaluation._qtype(doc, r[0]), int(r[1]) if r[1] else None, int(r[2]),
                                    {"true": True, "false": False}.get(r[3]), r[4] or None, r[5], int(r[6]),
                                    int(r[7])) for r in recs]
    raw = rows(a.project, f"SELECT record_id, slot, value FROM obs_eval_scores WHERE eval_id = '{eid}';") or []
    scores: dict[str, list[tuple[str | None, float]]] = {}
    for record_id, slot, value in raw:
        scores.setdefault(slot, []).append((evaluation._qtype(doc, record_id), float(value)))
    metrics = evaluation.metrics(records, scores)
    res["eval_metrics"] = metrics
    info({"eval_metrics": metrics})
    threshold = json.loads(POLICY.read_text(encoding="utf-8"))["thresholds"]["judge.eval.sufficiency.pass_threshold"]
    done = {r[0] for r in recs if r[5] == "done"}
    suff = {rid: v for rid, slot, v in raw if slot == "judge.eval.sufficiency" and rid in done}
    share = sum(float(v) >= threshold for v in suff.values()) / len(done) if done else 0.0
    target = SUFFICIENCY_SHARE * (a.reference_sufficiency if a.reference_sufficiency is not None else 1.0)
    res["sufficiency_share"] = round(share, 4)
    report(f"eval: sufficiency share >= {target:.3f} (B9)", share >= target, f"{share:.3f}")
    calls = metrics.get("calls_per_answer")
    report(f"eval: calls per answer median <= {CALLS_MEDIAN_MAX} (B9)", calls is not None and calls <= CALLS_MEDIAN_MAX,
           str(calls))
    tokens = [r.tokens for r in records if r.state == "done"]
    report(f"eval: at most {TOKENS_MAX} tokens per answer (B9)", bool(tokens) and max(tokens) <= TOKENS_MAX,
           str(max(tokens) if tokens else None))
    p95 = metrics.get("find_ms.p95")
    report(f"eval: find p95 < {FIND_P95_MS} ms (B9)", p95 is not None and p95 < FIND_P95_MS, str(p95))
    spent = rows(a.project, "SELECT coalesce(sum(CASE WHEN s.kind = 'settle' THEN s.settled_usd WHEN s.kind = 'reserve'"
                            " AND NOT EXISTS (SELECT 1 FROM agent_spend x WHERE x.reservation_id = s.id) THEN s.usd"
                            f" ELSE 0 END), 0) FROM agent_spend s WHERE s.run_id::text = '{eid}';")
    usd = float(spent[0][0]) if spent else None
    res["eval_spent_usd"] = usd
    report("eval: the ledger's spend is within --eval-cap-usd", usd is not None and usd <= a.eval_cap_usd, str(usd))


def run(c: httpx.Client, a: argparse.Namespace, res: dict[str, Any]) -> None:
    m = step_upload(c, a, res)
    if m is None or not SHA.fullmatch(str(m.get("sha256", ""))):
        report("the material under test is listed with its sha256", False)
        return
    res["material_id"] = m["id"]
    packs = active_packs(c, m["id"])
    report("upload: the material has exactly one active pack", packs is not None and len(packs) == 1,
           str(None if packs is None else len(packs)))
    ids = step_find(c, m["sha256"], res)
    step_remove_restore(c, a, m, ids, res)
    if ids:
        step_mlflow_stopped(c, a, m["sha256"], ids, res)
    if a.with_eval:
        step_eval(c, a, res)
    times = [v for k, v in res.items() if k.startswith("find_ms") and isinstance(v, float)]
    if times:
        info({"find_ms_median": statistics.median(times), "finds": len(times)})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="reader")
    ap.add_argument("--url", default="https://localhost")
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", default="", help="the reader.yaml `reader up` used (needed by --with-eval)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--pdf", help="the PDF to upload (outside the repository)")
    src.add_argument("--material", help="an imported material's id, reused without an upload")
    ap.add_argument("--language", default="ru")
    ap.add_argument("--cascade", action="store_true", help="remove the material together with its courses")
    ap.add_argument("--ready-wait-s", type=float, default=4 * 3600.0)
    ap.add_argument("--index-wait-s", type=float, default=2 * 3600.0)
    ap.add_argument("--session-min", type=int, default=8 * 60)
    ap.add_argument("--with-eval", action="store_true", help="PAID: the Haiku evaluation")
    ap.add_argument("--eval-set", default="")
    ap.add_argument("--eval-cap-usd", type=float, default=0.0)
    ap.add_argument("--eval-profile", default="mcp", choices=("mcp", "tutor"))
    ap.add_argument("--eval-wait-s", type=float, default=6 * 3600.0)
    ap.add_argument("--reference-sufficiency", type=float, default=None,
                    help="the strong model's sufficiency share on the same set (B9's relative target)")
    a = ap.parse_args()
    if a.with_eval and not (a.eval_set and a.config and a.eval_cap_usd > 0):
        ap.error("--with-eval needs --eval-set, --config and --eval-cap-usd > 0")
    out = Path(a.out)
    res: dict[str, Any] = {}
    if a.with_eval and not eval_caps(a):
        print(f"fails={plan_live.failures}")
        return 1
    gate = json.loads(POLICY.read_text(encoding="utf-8"))["gate"]["mode"]
    if not report("the search policy's gate is never_judge (find spends nothing)", gate == "never_judge", gate):
        print(f"fails={plan_live.failures}")
        return 1
    root = out / "caddy-root.crt"
    if not report("Caddy local root fetched", fetch_root(a.project, root) is not None):
        print(f"fails={plan_live.failures}")
        return 1
    token = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    insert, delete = session_sql(token, a.session_min)
    if report("this run's owner session created", psql(a.project, insert)[0] == 0):
        try:
            with httpx.Client(base_url=a.url, verify=str(root), timeout=120, cookies={COOKIE: token},
                              headers={"Origin": a.url}) as c:
                run(c, a, res)
        finally:
            report("this run's owner session deleted", psql(a.project, delete)[0] == 0)
            del token
    (out / "kl-results.json").write_text(json.dumps(res, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"fails={plan_live.failures}")
    return 1 if plan_live.failures else 0


if __name__ == "__main__":
    sys.exit(main())

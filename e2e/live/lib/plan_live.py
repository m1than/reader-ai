"""SRV-PLAN / WEB-PLAN live check against the running stack: preview, confirm without compile, replay, re-plan.

Run by e2e/live/plan.sh through the server environment (`uv run --project server`). Prints one `PASS name` /
`FAIL name` line per step and exits with the number of failed steps. Spends nothing: `compile_first` is always false.

Owner session (paired change, 2026-11-23, at the coordinator's request while the owner holds a real Safari passkey):
this check creates **one** session row for the owner, with a fresh random token whose sha256 is the only thing sent
to the database, and deletes **exactly that row** (by `id_sha256`) afterwards, also on failure. It creates no
passkey, and never touches the owner's other sessions or credentials (no `--reset-owner-passkeys`, no owner-wide
DELETE). The cookie lives only in this process's memory and in the screenshot helper's environment.

Output: OUT/plan-results.json with numbers and ids only. Lesson titles are book text: they are never printed or
written by this script (the screenshots, outside the repository, show them).
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from passkey_check import psql  # noqa: E402
from web_live import fetch_root, node_path  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
PILOT_PREFIX = "61e8d4c390ba"  # pilot/bashir/plan.yaml sha256 prefix
SESSION_COOKIE = "__Host-reader_session"
SESSION_TTL_MIN = 30
TIMEOUT = 60.0
failures = 0


def report(name: str, ok: bool, detail: str = "") -> bool:
    global failures
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f"\t{detail}" if detail and not ok else ""))
    failures += 0 if ok else 1
    return ok


def node_error(stderr: bytes) -> str:
    """The line of a crashed Node script's stderr that names the error (`Error: Cannot find module …`), else its
    last non-empty line; the tail of a stack (`…uleJob.run (node:internal/…) {`) names nothing."""
    lines = [ln.strip() for ln in stderr.decode("utf-8", "replace").splitlines() if ln.strip()]
    named = next((ln for ln in lines if re.match(r"^[A-Za-z]*Error\b", ln)), lines[-1] if lines else "")
    return named[:200]


SESSION_USERS = {  # fixed conditions, each picking exactly one user
    "owner": "role = 'owner'",
    "learner": "handle = 'live-check' AND role = 'learner' AND disabled_at IS NULL",  # web_live.py's `manage` step
}


def session_sql(
    token: str, ttl_min: int = SESSION_TTL_MIN, who: Literal["owner", "learner"] = "owner"
) -> tuple[str, str]:
    """The INSERT and the DELETE of this run's one session (the owner's, or the learner `live-check`'s), by its id
    hash only."""
    user = SESSION_USERS[who]
    h = hashlib.sha256(token.encode("utf-8")).hexdigest()
    insert = (
        "INSERT INTO sessions (id_sha256, owner_id, expires_at) "
        f"SELECT decode('{h}', 'hex'), id, now() + interval '{int(ttl_min)} minutes' FROM users WHERE {user};"
    )
    delete = f"DELETE FROM sessions WHERE id_sha256 = decode('{h}', 'hex');"
    return insert, delete


def check_api(c: httpx.Client, out: Path) -> dict[str, Any]:
    results: dict[str, Any] = {}
    r = c.get("/api/materials")
    mats = r.json().get("materials", []) if r.status_code == 200 else []
    pilot = next((m for m in mats if m.get("sha256", "").startswith(PILOT_PREFIX)), None)
    if not report("plan: the pilot is listed as imported", pilot is not None and pilot.get("status") == "imported"):
        return results
    assert pilot is not None
    mid = pilot["id"]
    results["material_id"] = mid
    # Read the owner's own plan before anything changes: it is restored afterwards (code review fix 5).
    stored = c.get("/api/plans", params={"material_id": mid})
    results["stored_before"] = stored.status_code
    owner_plan: dict[str, Any] | None = stored.json()["inputs"] if stored.status_code == 200 else None
    if owner_plan is not None:
        results["owner_plan"] = {k: owner_plan[k] for k in ("total_weeks", "minutes_per_day", "rate")}
    today = dt.date.today().isoformat()
    body = {"material_id": mid, "total_weeks": 12, "minutes_per_day": 60, "today": today}
    r = c.post("/api/plans/preview", json=body)
    ok = report("plan: preview 12 weeks × 60 min answers 200", r.status_code == 200, str(r.status_code))
    if not ok:
        return results
    p = r.json()
    s, e = p["summary"], p["estimate"]
    results["preview"] = {
        k: s[k] for k in ("lesson_count", "fixed_count", "new_count", "study_days", "days_left", "minutes_mean",
                          "minutes_max", "required_minutes", "fits", "reasons")
    } | {k: e[k] for k in ("course_low_usd", "course_high_usd", "mean_lesson_kchars", "extrapolated")}
    results["preview"]["first_lesson"] = e["first_lesson"]
    report("plan: 12 weeks spread over 84 days, one lesson a day", s["study_days"] == 84 and s["new_count"] <= 84)
    report("plan: every page planned once", [pg for x in p["lessons"] for pg in range(x["pages"][0], x["pages"][1] + 1)]
           == list(range(1, p["lessons"][-1]["pages"][1] + 1)))
    report("plan: the estimate is flagged as an extrapolation", e["extrapolated"] is True)
    timings = []
    for _ in range(20):
        r2 = c.post("/api/plans/preview", json=body)
        timings.append(r2.elapsed.total_seconds() * 1000)
    timings.sort()
    results["preview_p95_ms"] = round(timings[18], 1)
    report("plan: preview p95 ≤ 500 ms over 20 calls (NFR-PLAN-1)", timings[18] <= 500, f"{timings[18]:.0f} ms")
    weeks = 12
    if not s["fits"]:
        # The whole pilot at the owner's rate needs more than 84 hours: the plan must say so and suggest a fit.
        sug = s["suggest"] or {}
        results["suggest_at_12_weeks"] = sug
        if not report("plan: 12 weeks × 60 min does not fit and a weeks suggestion is given",
                      isinstance(sug.get("total_weeks"), int), ",".join(s["reasons"])):
            return results
        weeks = sug["total_weeks"]
        body = body | {"total_weeks": weeks}
        r = c.post("/api/plans/preview", json=body)
        p = r.json()
        results["preview_suggested"] = {k: p["summary"][k] for k in ("lesson_count", "new_count", "study_days",
                                                                     "minutes_mean", "minutes_max", "fits")}
        if not report(f"plan: the suggested {weeks} weeks fit", r.status_code == 200 and p["summary"]["fits"]):
            return results
    results["weeks"] = weeks
    if owner_plan is None:
        _mutate(c, mid, body, p, weeks, results)
        return results
    # The owner has a plan of their own: run the mutating steps, then restore its weeks, minutes and rate. First check
    # that the owner's inputs still give a plan that fits today; otherwise the restore could fail halfway, so the
    # mutating steps are skipped and the run says so.
    restore = {"material_id": mid, "total_weeks": owner_plan["total_weeks"],
               "minutes_per_day": owner_plan["minutes_per_day"], "rate": owner_plan["rate"], "today": today}
    r = c.post("/api/plans/preview", json=restore)
    if r.status_code != 200 or not r.json()["summary"]["fits"]:
        results["mutating_steps"] = "skipped: the owner's stored plan does not fit today, so it could not be restored"
        report("plan: mutating steps skipped (the owner's own plan would not be restorable today)", True)
        return results
    try:
        _mutate(c, mid, body, p, weeks, results)
    finally:
        r = c.post("/api/plans/preview", json=restore)
        ok = r.status_code == 200
        if ok:
            r = c.post("/api/plans/confirm", json=restore | {"plan_sha256": r.json()["plan_sha256"], "compile_first": False})
            ok = r.status_code == 200
        got = c.get("/api/plans", params={"material_id": mid}).json() if ok else {}
        report("plan: the owner's own plan restored (weeks, minutes, rate)",
               ok and all(got["inputs"][k] == owner_plan[k] for k in ("total_weeks", "minutes_per_day", "rate")),
               f"{r.status_code} {r.text[:80]}")
        results["owner_plan_restored"] = ok
    return results


def _mutate(c: httpx.Client, mid: str, body: dict[str, Any], p: dict[str, Any], weeks: int,
            results: dict[str, Any]) -> None:
    """Confirm without compile, replay, re-plan with 4 more weeks, back."""
    r = c.post("/api/plans/confirm", json=body | {"plan_sha256": p["plan_sha256"], "compile_first": False})
    ok = report("plan: confirm without compile answers 200", r.status_code == 200, f"{r.status_code} {r.text[:80]}")
    if not ok:
        return
    conf = r.json()
    results["confirm"] = {k: conf[k] for k in ("course_id", "plan_course_id", "created", "removed", "replayed")} | {
        "lessons": len(conf["lessons"]), "compile": conf["compile"]}
    report("plan: no compile run was started", conf["compile"] is None)
    report("plan: ordinals follow the plan", [x["ordinal"] for x in conf["lessons"]] == list(range(1, len(conf["lessons"]) + 1)))
    r = c.post("/api/plans/confirm", json=body | {"plan_sha256": p["plan_sha256"], "compile_first": False})
    report("plan: the same confirm replays", r.status_code == 200 and r.json()["replayed"] is True
           and r.json()["lessons"] == conf["lessons"])
    r = c.get("/api/plans", params={"material_id": mid})
    report("plan: GET /api/plans returns the stored plan", r.status_code == 200 and r.json()["plan_sha256"] == p["plan_sha256"])
    # re-plan: 4 more weeks, the deadline moves from the stored start
    body16 = body | {"total_weeks": weeks + 4}
    r = c.post("/api/plans/preview", json=body16)
    ok = report("plan: re-plan preview with 4 more weeks answers 200", r.status_code == 200)
    if ok:
        p16 = r.json()
        results["replan_preview"] = {k: p16["summary"][k] for k in ("lesson_count", "fixed_count", "new_count", "study_days", "fits")}
        r = c.post("/api/plans/confirm", json=body16 | {"plan_sha256": p16["plan_sha256"], "compile_first": False})
        ok = report("plan: re-plan confirm answers 200", r.status_code == 200, str(r.status_code))
        if ok:
            rc = r.json()
            results["replan_confirm"] = {k: rc[k] for k in ("created", "removed", "replayed")} | {"lessons": len(rc["lessons"])}
            got = c.get("/api/plans", params={"material_id": mid}).json()
            report("plan: the stored plan is the re-planned one, start date kept",
                   got["inputs"]["total_weeks"] == weeks + 4 and got["inputs"]["start_date"] == p["inputs"]["start_date"])
    # back to the first confirmed plan, so the stack is left with it
    p12 = c.post("/api/plans/preview", json=body).json()
    r = c.post("/api/plans/confirm", json=body | {"plan_sha256": p12["plan_sha256"], "compile_first": False})
    report(f"plan: back to {weeks} weeks", r.status_code == 200)
    if r.status_code == 200:
        results["final"] = {k: r.json()[k] for k in ("created", "removed")} | {"lessons": len(r.json()["lessons"])}


def shots(url: str, spki: str, root_pem: Path, token: str, out: Path, shots_dir: str, weeks: int) -> None:
    env = {
        "PLAN_WEEKS": str(weeks),
        "PATH": node_path(),
        "HOME": os.environ.get("HOME", ""),
        "READER_URL": url,
        "READER_CA_SPKI": spki,
        "NODE_EXTRA_CA_CERTS": str(root_pem.resolve()),
        "READER_SESSION": token,
        "PLAN_SHOTS": shots_dir,
        "NODE_PATH": str(REPO / "web" / "node_modules"),
    }
    done = subprocess.run(["node", str(Path(__file__).with_name("plan_shots.mjs"))], env=env, capture_output=True,
                          timeout=300, check=False, cwd=REPO / "web")
    for line in done.stdout.decode("utf-8", "replace").splitlines():
        if line.startswith(("PASS ", "FAIL ")):
            report(line[5:], line.startswith("PASS "))
    if done.returncode != 0 and not done.stdout:
        report("plan: screenshots taken", False, node_error(done.stderr))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="reader")
    parser.add_argument("--url", default="https://localhost")
    parser.add_argument("--out", required=True)
    parser.add_argument("--shots", default="", help="directory for screenshots (outside the repository)")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    root_pem = out / "caddy-root.crt"
    spki = fetch_root(args.project, root_pem)
    if not report("plan: Caddy local root fetched", spki is not None):
        return failures
    assert spki is not None
    count_sql = (
        "SELECT (SELECT count(*) FROM webauthn_credentials c JOIN users u ON u.id = c.owner_id WHERE u.role = 'owner')"
        " || ' ' || (SELECT count(*) FROM sessions s JOIN users u ON u.id = s.owner_id WHERE u.role = 'owner'"
        " AND s.revoked_at IS NULL AND s.expires_at > now());"
    )
    _, before = psql(args.project, count_sql)
    token = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    insert, delete = session_sql(token)
    code, _ = psql(args.project, insert)
    if not report("plan: one owner session created for this run (by id)", code == 0):
        return failures
    results: dict[str, Any] = {}
    try:
        with httpx.Client(base_url=args.url, verify=str(root_pem), timeout=TIMEOUT,
                          cookies={SESSION_COOKIE: token}, headers={"Origin": args.url}) as c:
            report("plan: the session is the owner's", c.get("/api/me").json().get("role") == "owner")
            results = check_api(c, out)
        if args.shots:
            shots(args.url, spki, root_pem, token, out, args.shots, int(results.get("weeks", 12)))
    finally:
        code, _ = psql(args.project, delete)
        report("plan: this run's session deleted (by id; no other session or passkey touched)", code == 0)
        del token
        _, after = psql(args.project, count_sql)
        results["owner_passkeys_and_live_sessions"] = {"before": before, "after": after}
        report("plan: the owner's passkeys and live sessions are unchanged", before == after and before != "",
               f"{before} -> {after}")
    (out / "plan-results.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n", "utf-8")
    return failures


if __name__ == "__main__":
    sys.exit(main())

"""Upload track live check (SRV-INGEST FR-INGEST-18..23, WEB-IMPORT, OPS-DEPLOY FR-DEPLOY-14) against `reader up`.

Run by e2e/live/upload.sh through the server environment (`uv run --project server`), with `reader-ingest --watch`
running (`reader up` starts it). Prints one `PASS name` / `FAIL name` line per step and exits with the number of
failed steps. Spends nothing: no model call; the synthetic PDF is VEC-INGEST-2's generator output (no book text).

Steps:
1. the converter is online;
2. the browser uploads this run's synthetic PDF on /import and follows it to Ready (upload_page.mjs: axe at 1280,
   1024 and 390 px, no CSP violation); the time to ready and the worker's memory.peak are recorded;
3. a small generated PDF is uploaded and cancelled: no row, no inbox file afterwards;
4. a body of exactly 209,715,200 bytes passes Caddy and the api (201), is fetched by the watcher (the fetch time is
   read from the watcher's log by upload id), fails `convert_failed` (junk pages) and is discarded;
5. 209,715,201 bytes are 413.

Owner session: one row created for this run and deleted by its id hash afterwards, as plan_live.py does. The
synthetic PDF is this run's copy (OUT/reader-live-upload-<tag>.pdf: the generator's bytes plus a comment line, a new
sha256 per run). Cleanup: only what this check created. The imported synthetic material is soft-deleted through the
owner's delete route (FR-INGEST-31): its `materials`, `ingests` and `base_packs` rows are a permanent tombstone
(FR-INGEST-32/-44; the database triggers refuse their DELETE), so each run leaves one deleted material, its pack and
its inbox original on the stack. The cancelled and the cap uploads (no pack) are removed by upload id and sha256 as
before (rows, job keys, inbox file, stored artifact). An active synthetic material left by an interrupted earlier run
is removed the same way first, so runs against one stack must be serial (a parallel run's upload would be swept).
Output: OUT/upload-results.json with numbers and ids only.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from passkey_check import compose, psql  # noqa: E402
from plan_live import node_error, report, session_sql  # noqa: E402
from web_live import fetch_root, node_path  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
SYNTHETIC = REPO / "spec" / "fixtures" / "SRV-INGEST" / "synthetic.pdf"
SYNTHETIC_SHA = hashlib.sha256(SYNTHETIC.read_bytes()).hexdigest()
SYNTHETIC_PREFIX = "reader-live-upload-"  # the filename (and so the display title) of every run's copy
SYNTHETIC_NAME = re.compile(rf"{SYNTHETIC_PREFIX}[0-9a-f]{{8}}\.pdf")
SYNTHETIC_SIZE = SYNTHETIC.stat().st_size + len("%reader-live-upload 01234567\n")
SESSION_COOKIE = "__Host-reader_session"
CAP = 209_715_200
WATCH_LOG = Path.home() / "Library" / "Application Support" / "reader-ai" / "run" / "ingest-watch.log"
INBOX = "/var/lib/reader/blobs/inbox"
STORE = "/var/lib/reader/blobs/ingest"
SHA = re.compile(r"[0-9a-f]{64}")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def pdf(size: int) -> bytes:
    """A body that passes the magic check (VEC-INGEST-7) and is not a document: junk pages fail conversion."""
    head = b"%PDF-1.7\n%" + secrets.token_hex(16).encode() + b"\n"
    tail = b"\n%%EOF\n"
    return head + b"x" * (size - len(head) - len(tail)) + tail


def post(c: httpx.Client, body: bytes, name: str) -> httpx.Response:
    return c.post(
        "/api/materials/uploads",
        params={"language": "other"},
        content=body,
        headers={"Content-Type": "application/pdf", "X-Reader-Filename": name},
        timeout=600,
    )


def wait_state(c: httpx.Client, upload_id: str, states: set[str], limit_s: float) -> dict[str, Any] | None:
    deadline = time.monotonic() + limit_s
    while time.monotonic() < deadline:
        r = c.get(f"/api/materials/uploads/{upload_id}")
        if r.status_code == 200 and r.json().get("state") in states:
            return dict(r.json())
        time.sleep(2)
    return None


def worker_file_exists(project: str, path: str) -> bool:
    return compose(project, "exec", "-T", "worker", "test", "-e", path).returncode == 0


def memory_peak(project: str) -> int | None:
    done = compose(project, "exec", "-T", "worker", "cat", "/sys/fs/cgroup/memory.peak")
    text = done.stdout.decode("ascii", "replace").strip()
    return int(text) if done.returncode == 0 and text.isdigit() else None


def fetch_seconds(upload_id: str) -> float | None:
    """claim → fetch_done of this upload in the watcher's log (lines hold ids, sizes and timings only)."""
    if not UUID.fullmatch(upload_id) or not WATCH_LOG.exists():
        return None
    stamps: dict[str, float] = {}
    for line in WATCH_LOG.read_text(encoding="utf-8", errors="replace").splitlines():
        if f"id={upload_id}" not in line:
            continue
        for event in ("upload_claimed", "fetch_done"):
            if event in line and event not in stamps:
                stamp = line[:23]  # logging's asctime: YYYY-MM-DD HH:MM:SS,mmm
                stamps[event] = time.mktime(time.strptime(stamp[:19], "%Y-%m-%d %H:%M:%S")) + int(stamp[20:23]) / 1000
    if {"upload_claimed", "fetch_done"} <= stamps.keys():
        return round(stamps["fetch_done"] - stamps["upload_claimed"], 1)
    return None


def cleanup(project: str, upload_id: str, sha: str) -> bool:
    """Remove exactly this upload: its material rows, job keys, inbox file and stored artifact."""
    if not (UUID.fullmatch(upload_id) and SHA.fullmatch(sha)):
        return False
    _, artifacts = psql(
        project,
        f"SELECT i.artifact_id FROM ingests i JOIN materials m ON m.id = i.material_id WHERE m.sha256 = '{sha}';",
    )
    ingests = f"SELECT i.id FROM ingests i JOIN materials m ON m.id = i.material_id WHERE m.sha256 = '{sha}'"
    sql = (
        "BEGIN;"
        f"DELETE FROM search_chunks WHERE ingest_id IN ({ingests});"
        f"DELETE FROM search_embeds WHERE ingest_id IN ({ingests});"
        f"DELETE FROM ingests WHERE id IN ({ingests});"
        f"DELETE FROM materials WHERE sha256 = '{sha}';"
        f"DELETE FROM procrastinate_jobs WHERE lock IN (SELECT key FROM job_keys WHERE args->>'material_sha256' = '{sha}');"
        f"DELETE FROM job_keys WHERE args->>'material_sha256' = '{sha}';"
        f"DELETE FROM uploads WHERE id = '{upload_id}' AND sha256 = '{sha}';"
        "COMMIT;"
    )
    if psql(project, sql)[0] != 0:  # e.g. a pack's `ingests` row (its trigger refuses): its files stay too
        return False
    ok = compose(project, "exec", "-T", "worker", "rm", "-f", f"{INBOX}/{sha}.pdf").returncode == 0
    for artifact in artifacts.split():
        if SHA.fullmatch(artifact):
            ok &= compose(project, "exec", "-T", "worker", "rm", "-rf", f"{STORE}/{artifact}").returncode == 0
    return ok


def run_synthetic(out: Path) -> Path:
    """This run's copy of VEC-INGEST-2's synthetic PDF: the generator's bytes plus one PDF comment line after
    `%%EOF` carrying a random tag, so its sha256 is new on every run. An imported material is permanent (SRV-INGEST
    FR-INGEST-32/-44: `materials`, `ingests` and `base_packs` rows are never deleted; their triggers refuse it), so
    the same bytes could be walked to Ready only once per stack; after that the upload would dedupe."""
    tag = secrets.token_hex(4)
    path = out / f"{SYNTHETIC_PREFIX}{tag}.pdf"
    path.write_bytes(SYNTHETIC.read_bytes() + f"%reader-live-upload {tag}\n".encode("ascii"))
    return path


def is_synthetic(material: dict[str, Any]) -> bool:
    """An upload this check made: a run's copy (its exact filename and size) or, before 2026-12-07, the
    generator's bytes themselves. A config-declared material (no `upload`) never matches."""
    upload = material.get("upload")
    if not isinstance(upload, dict):
        return False
    if material.get("sha256") == SYNTHETIC_SHA:
        return True
    return bool(SYNTHETIC_NAME.fullmatch(str(upload.get("filename", "")))) and upload.get("size") == SYNTHETIC_SIZE


def soft_delete(c: httpx.Client, material: dict[str, Any]) -> bool:
    """The owner's delete of an imported material (FR-INGEST-31, typed confirmation = its display title): the row
    stays as a tombstone, it leaves the active list. Retried while the material is busy (its embed job may still
    run right after Ready)."""
    deadline = time.monotonic() + 300
    while True:
        r = c.request("DELETE", f"/api/materials/{material['id']}", json={"confirm": material.get("title")})
        if r.status_code != 409 or r.json().get("error") != "material_busy" or time.monotonic() > deadline:
            return r.status_code == 200 and r.json().get("deleted_at") is not None
        time.sleep(5)


def safely(name: str, fn: Any, *args: Any) -> bool:
    """One cleanup step reported as `name`: an exception (a non-JSON 5xx, a timeout) is a FAIL line carrying the
    exception's type only, and the next step still runs."""
    try:
        return report(name, bool(fn(*args)))
    except (httpx.HTTPError, ValueError, KeyError, subprocess.SubprocessError) as e:
        return report(name, False, type(e).__name__)


def remove(c: httpx.Client, project: str, material: dict[str, Any]) -> bool:
    """An imported synthetic material (an `ingests` row exists: `converter_version` is set, whatever the upload's
    state, `indexing` and an embed `failed` included) is soft-deleted; one never imported has no pack and is
    removed by id as before."""
    upload = material.get("upload") or {}
    if material.get("converter_version") is not None:
        return soft_delete(c, material)
    return cleanup(project, str(upload.get("id", "")), str(material.get("sha256", "")))


def browser_upload(url: str, spki: str, root_pem: Path, token: str, out: Path, pdf_path: Path) -> None:
    env = {
        "PATH": node_path(),
        "HOME": os.environ.get("HOME", ""),
        "READER_URL": url,
        "READER_CA_SPKI": spki,
        "NODE_EXTRA_CA_CERTS": str(root_pem.resolve()),
        "READER_SESSION": token,
        "UPLOAD_PDF": str(pdf_path),
        "NODE_PATH": str(REPO / "web" / "node_modules"),
    }
    done = subprocess.run(["node", str(Path(__file__).with_name("upload_page.mjs"))], env=env, capture_output=True,
                          timeout=1200, check=False, cwd=REPO / "web")
    for line in done.stdout.decode("utf-8", "replace").splitlines():
        if line.startswith(("PASS ", "FAIL ")):
            report(line[5:], line.startswith("PASS "))
    if done.returncode != 0 and not done.stdout:
        report("upload: the browser run finished", False, node_error(done.stderr))
    (out / "upload-page.txt").write_bytes(done.stdout)


def offline_case(c: httpx.Client, args: argparse.Namespace, created: list[tuple[str, str]]) -> dict[str, Any]:
    """Opt-in (`--with-offline`): stop only the ingest watcher (never the stack), check that an upload stays
    `queued` and the converter reads `offline`, then start the watcher again as `reader up` does (OPS-CLI
    FR-CLI-23's spawn) and see it come back online. The watcher is restarted on every path."""
    from types import SimpleNamespace

    from reader.cli import ingest_watch
    from reader.config import load_config

    results: dict[str, Any] = {}
    config = Path(args.config).resolve()
    data_dir = ingest_watch.data_dir_of(load_config(config), config)
    held = ingest_watch.holder(data_dir)
    if not report("offline: the ingest watcher runs and is idle", held is not None and held.busy == "none"):
        return results
    ctx = SimpleNamespace(kill=os.kill, monotonic=time.monotonic, sleep=time.sleep)
    uid: str | None = None
    try:
        stopped = ingest_watch.stop(ctx, data_dir)  # SIGTERM to the lock's pid only; SIGKILL after 15 s
        report("offline: the ingest watcher stopped", stopped and ingest_watch.holder(data_dir) is None)
        body = pdf(4096)
        r = post(c, body, "Synthetic offline.pdf")
        if report("offline: an upload is accepted with the watcher stopped (201)", r.status_code == 201, str(r.status_code)):
            uid = r.json()["id"]
            created.append((uid, hashlib.sha256(body).hexdigest()))
            time.sleep(65)  # the converter is offline once its last heartbeat is 60 s old (FR-INGEST-23)
            state = c.get("/api/materials/converter").json().get("state")
            report("offline: the converter reads offline", state == "offline", str(state))
            seen = c.get(f"/api/materials/uploads/{uid}").json()
            report("offline: the upload stays queued", seen.get("state") == "queued", str(seen.get("state")))
    finally:
        env = {k: v for k, v in os.environ.items() if k in ingest_watch.ALLOWED}
        run_dir = Path.home() / "Library" / "Application Support" / "reader-ai" / "run"
        restarted = True
        try:
            ingest_watch.spawn(ingest_watch.watcher_argv(config), env, run_dir / ingest_watch.LOG_NAME)
        except OSError:
            restarted = False
        deadline = time.monotonic() + 180  # the watcher's start includes the run-time cross-process probe
        online = False
        while restarted and time.monotonic() < deadline and not online:
            time.sleep(5)
            online = c.get("/api/materials/converter").json().get("state") == "online"
        report("offline: the ingest watcher restarted and is online again", online)
    if uid is not None:  # junk pages: the restarted watcher converts it and it fails; cleanup removes it by id
        done = wait_state(c, uid, {"failed", "ready"}, args.cap_wait_s)
        results["offline_upload_after_restart"] = None if done is None else done.get("state")
    return results


def run(c: httpx.Client, args: argparse.Namespace, spki: str, root_pem: Path, token: str, out: Path) -> dict[str, Any]:
    results: dict[str, Any] = {}
    created: list[tuple[str, str]] = []
    imported: dict[str, Any] | None = None
    pdf_path = run_synthetic(out)
    synthetic_sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    try:
        converter = c.get("/api/materials/converter").json()
        report("upload: the converter is online", converter.get("state") == "online", json.dumps(converter))
        for old in [m for m in c.get("/api/materials").json().get("materials", []) if is_synthetic(m)]:
            safely(f"upload: an earlier run's synthetic upload {old['id']} removed", remove, c, args.project, old)
        peak_before = memory_peak(args.project)
        started = time.monotonic()
        browser_upload(args.url, spki, root_pem, token, out, pdf_path)
        mine = next((m for m in c.get("/api/materials").json().get("materials", []) if m.get("sha256") == synthetic_sha), None)
        if mine and mine.get("upload"):
            imported = mine
            results["synthetic_upload_id"] = mine["upload"]["id"]
            results["synthetic_state"] = mine["upload"]["state"]
            results["synthetic_seconds_to_ready"] = round(time.monotonic() - started, 1)
            report("upload: the synthetic PDF reached ready", mine["upload"]["state"] == "ready")
        else:
            report("upload: the synthetic PDF is listed as an upload", False)
        results["worker_memory_peak_before"] = peak_before
        results["worker_memory_peak_after"] = memory_peak(args.project)

        small = pdf(4096)
        r = post(c, small, "Synthetic cancel.pdf")
        if report("upload: a small PDF is accepted (201)", r.status_code == 201, str(r.status_code)):
            uid, sha = r.json()["id"], hashlib.sha256(small).hexdigest()
            created.append((uid, sha))
            gone = c.post(f"/api/materials/uploads/{uid}/cancel")
            if gone.status_code == 409:  # converted already and failed: Discard instead
                wait_state(c, uid, {"failed"}, 300)
                gone = c.delete(f"/api/materials/uploads/{uid}")
            ok = gone.status_code == 200 and c.get(f"/api/materials/uploads/{uid}").status_code == 404
            report("upload: cancel leaves no row", ok, str(gone.status_code))
            report("upload: cancel leaves no inbox file", not worker_file_exists(args.project, f"{INBOX}/{sha}.pdf"))

        body = pdf(CAP)
        t0 = time.monotonic()
        r = post(c, body, "Synthetic cap.pdf")
        results["cap_upload_seconds"] = round(time.monotonic() - t0, 1)
        if report("upload: exactly 209,715,200 bytes pass Caddy and the api (201)", r.status_code == 201, str(r.status_code)):
            uid, sha = r.json()["id"], hashlib.sha256(body).hexdigest()
            created.append((uid, sha))
            failed = wait_state(c, uid, {"failed"}, args.cap_wait_s)
            report("upload: the cap body is fetched and fails conversion", failed is not None and failed.get("code") == "convert_failed",
                   json.dumps(failed))
            results["cap_fetch_seconds"] = fetch_seconds(uid)
            gone = c.delete(f"/api/materials/uploads/{uid}")
            report("upload: Discard removes the cap upload", gone.status_code == 200, str(gone.status_code))
            report("upload: Discard leaves no inbox file", not worker_file_exists(args.project, f"{INBOX}/{sha}.pdf"))
        del body
        r = post(c, pdf(CAP + 1), "Synthetic over.pdf")
        report("upload: 209,715,201 bytes are 413", r.status_code == 413, str(r.status_code))
        if args.with_offline:
            results |= offline_case(c, args, created)
    finally:
        if imported is not None:
            def again(m: dict[str, Any]) -> bool:  # re-read: its ingest now, and the title the delete confirms
                listed = c.get("/api/materials").json().get("materials", [])
                return remove(c, args.project, next((x for x in listed if x.get("id") == m["id"]), m))

            safely(f"upload: the synthetic material {imported['id']} soft-deleted (imported) or removed by id",
                   again, imported)
        for uid, sha in created:
            safely(f"upload: cleanup of {uid[:8]}", cleanup, args.project, uid, sha)
    return results


def main() -> int:
    import plan_live  # report() counts failures in plan_live's module state

    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="reader")
    parser.add_argument("--url", default="https://localhost")
    parser.add_argument("--out", required=True)
    parser.add_argument("--cap-wait-s", type=float, default=1800.0)
    parser.add_argument("--with-offline", action="store_true", help="also stop and restart only the ingest watcher")
    parser.add_argument("--config", default="", help="the reader.yaml `reader up` used (needed by --with-offline)")
    args = parser.parse_args()
    if args.with_offline and not args.config:
        parser.error("--with-offline needs --config (the reader.yaml `reader up` used)")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    root_pem = out / "caddy-root.crt"
    spki = fetch_root(args.project, root_pem)
    if not report("upload: Caddy local root fetched", spki is not None):
        return plan_live.failures
    assert spki is not None
    token = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    insert, delete = session_sql(token)
    if not report("upload: this run's owner session created", psql(args.project, insert)[0] == 0):
        return plan_live.failures
    results: dict[str, Any] = {}
    try:
        with httpx.Client(base_url=args.url, verify=str(root_pem), timeout=120,
                          cookies={SESSION_COOKIE: token}, headers={"Origin": args.url}) as c:
            results = run(c, args, spki, root_pem, token, out)
    finally:
        report("upload: this run's owner session deleted", psql(args.project, delete)[0] == 0)
        del token
    (out / "upload-results.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return plan_live.failures


if __name__ == "__main__":
    sys.exit(main())

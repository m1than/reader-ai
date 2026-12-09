# @trace FR-DEPLOY-2, FR-DEPLOY-7, FR-DEPLOY-9, FR-DEPLOY-13, FR-DEPLOY-14
"""OPS-DEPLOY [config] Caddyfile text and the derived caddy image, [image] checks (`caddy adapt`, postgres
uid), the [image: registry] check (arm64 manifests; only with READER_TEST_REGISTRY=1) and the [image: build]
check of reader-caddy:local (only with READER_TEST_IMAGE_BUILD=1)."""

import base64
import hashlib
import json
import os
import re
from typing import Any

import pytest

from .conftest import (
    CADDYFILE,
    DEPLOY,
    PROFILES,
    registry,
    render,
    requires_docker_cli,
    requires_docker_daemon,
    requires_registry_opt_in,
    run_ok,
)

HEADERS = {
    "Strict-Transport-Security", "Content-Security-Policy", "X-Content-Type-Options", "Referrer-Policy",
}


@requires_docker_cli
def test_caddyfile_text() -> None:
    assert CADDYFILE.exists()
    text = CADDYFILE.read_text()
    assert "localhost {" in text
    assert "tls internal" in text
    assert "admin localhost:2019" in text
    assert "frame-ancestors 'none'" in text
    assert all(h in text for h in HEADERS)
    # FR-DEPLOY-7: one CSP per response, by two complementary matchers on the same pattern.
    assert "\t@app not path /storybook/*\n" in text
    assert "\t@storybook path /storybook/*\n" in text
    assert f'\theader @app Content-Security-Policy "{APP_CSP}"\n' in text
    assert text.count("Content-Security-Policy") == 4  # app, Storybook, the 8443 and the 8444 sites
    # The app's site only: the 8443 dashboard site has its own measured CSP (FR-DEPLOY-13, SRV-OBS FR-OBS-9),
    # and Storybook's own line is checked by test_storybook_csp.
    app_site = text.split("\nlocalhost:8443 {", 1)[0]
    app_lines = [ln for ln in app_site.splitlines() if not ln.startswith("\theader @storybook ")]
    assert "data:" not in "\n".join(app_lines)
    assert "unsafe-inline" not in "\n".join(app_lines)
    assert "try_files {path} /index.html" in text
    # Assets are files only: their handler has a file server and no fallback to the SPA index.
    assets = text.split("handle /assets/* {", 1)[1].split("}", 1)[0] if "handle /assets/* {" in text else ""
    assert "file_server" in assets
    assert "try_files" not in assets


# WEB-UI's app CSP (V.OPS-DEPLOY-web, FR-DEPLOY-7).
APP_CSP = (
    "default-src 'self'; img-src 'self' blob:; connect-src 'self' wss://localhost; frame-src 'none'; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
# Storybook's CSP (WEB-UI FR-UI-36, FR-DEPLOY-7) without its script hashes, which come from the build.
STORYBOOK_DIRECTIVES = {
    "default-src": ["'self'"],
    "style-src": ["'self'", "'unsafe-inline'"],
    "img-src": ["'self'", "blob:"],
    "font-src": ["'self'", "data:"],
    "connect-src": ["'self'"],
    "frame-src": ["'self'"],
    "object-src": ["'none'"],
    "base-uri": ["'none'"],
    "form-action": ["'self'"],
    "frame-ancestors": ["'self'"],
}
SCRIPT_HASH = re.compile(r"'sha256-[A-Za-z0-9+/]{43}='")


def storybook_csp_line(text: str) -> str:
    """The value of the Caddyfile's `header @storybook Content-Security-Policy "…"` line."""
    (line,) = [ln for ln in text.splitlines() if ln.startswith("\theader @storybook ")]
    m = re.fullmatch(r'\theader @storybook Content-Security-Policy "([^"]+)"', line)
    assert m, line
    return m.group(1)


def storybook_csp(text: str) -> dict[str, list[str]]:
    """The directives of the Caddyfile's Storybook CSP."""
    directives = [d.split() for d in storybook_csp_line(text).split(";")]
    names = [d[0] for d in directives]
    assert len(names) == len(set(names)), names
    return {d[0]: d[1:] for d in directives}


def test_storybook_csp() -> None:
    """FR-DEPLOY-7: Storybook's CSP; scripts from the origin and by hash only (it shares the app's origin)."""
    csp = storybook_csp(CADDYFILE.read_text())
    script = csp.pop("script-src")
    assert script[0] == "'self'"
    assert script[1:], script
    assert all(SCRIPT_HASH.fullmatch(s) for s in script[1:]), script
    assert len(set(script)) == len(script)
    assert csp == STORYBOOK_DIRECTIVES


def test_storybook_route_is_files_only() -> None:
    """FR-DEPLOY-7: /storybook redirects; /storybook/* serves the build, prefix stripped, no fallback."""
    text = CADDYFILE.read_text()
    assert "\tredir /storybook /storybook/ 308\n" in text
    opener = "handle_path /storybook/* {"
    assert text.count(opener) == 1
    block = text.split(opener, 1)[1].split("}", 1)[0]
    assert [ln.strip() for ln in block.strip().splitlines()] == ["root * /srv/storybook", "file_server"]
    # Storybook's block sits before the SPA's catch-all handle (Caddy keeps handle_path and handle in order).
    assert text.index(opener) < text.index("\thandle {\n\t\troot * /srv/spa")
CADDY_DOCKERFILE = DEPLOY / "images" / "caddy.Dockerfile"


def _caddy_runtime_image() -> str:
    """The pinned caddy image of caddy.Dockerfile's runtime (last) stage."""
    assert CADDY_DOCKERFILE.exists(), CADDY_DOCKERFILE
    lines = CADDY_DOCKERFILE.read_text().splitlines()
    froms = [ln.split()[1] for ln in lines if ln.upper().startswith("FROM ")]
    assert froms, "caddy.Dockerfile has no FROM"
    return froms[-1]


@requires_docker_cli
def test_caddy_service_is_the_derived_image() -> None:
    caddy = render()["services"]["caddy"]
    assert caddy["image"] == "reader-caddy:local"
    assert caddy["build"]["dockerfile"] == "deploy/images/caddy.Dockerfile"
    assert _caddy_runtime_image().startswith("caddy:2-alpine@sha256:")
    text = CADDY_DOCKERFILE.read_text()
    assert "COPY --from=web /web/dist /srv/spa" in text
    assert "RUN npx vite build" in text
    # WEB-UI FR-UI-36: Storybook built in the same stage, telemetry off, into the runtime image.
    assert "RUN STORYBOOK_DISABLE_TELEMETRY=1 npx storybook build --quiet -o /web/storybook-static" in text
    assert "COPY --from=web /web/storybook-static /srv/storybook" in text


def _story_imports_outside_web() -> set[str]:
    """Repository paths that non-test modules of web/src and web/.storybook import from outside web/."""
    web = DEPLOY.parent / "web"
    found: set[str] = set()
    sources = (".ts", ".tsx", ".js", ".jsx", ".mjs")
    files = [
        p
        for root in (web / "src", web / ".storybook")
        for p in root.rglob("*")
        if p.suffix in sources and ".test." not in p.name
    ]
    for path in files:
        for spec in re.findall(r"""(?:from|import)\s+['"](\.[^'"]+)['"]""", path.read_text(encoding="utf-8")):
            target = (path.parent / spec).resolve()
            if not target.is_relative_to(web):
                found.add(target.relative_to(DEPLOY.parent).as_posix())
    return found


def test_storybook_build_copies_exactly_the_fixtures_stories_import() -> None:
    """FR-DEPLOY-2: caddy.Dockerfile's fixture COPY lines equal the stories' imports from outside web/."""
    lines = [ln.split() for ln in CADDY_DOCKERFILE.read_text().splitlines() if ln.startswith("COPY spec/")]
    assert all(len(ln) == 3 and ln[2] == "/" + ln[1] for ln in lines), lines
    imports = _story_imports_outside_web()
    assert imports, imports
    assert all(p.startswith("spec/fixtures/") for p in imports), imports
    assert {ln[1] for ln in lines} == imports


def test_vite_config_imports_are_copied() -> None:
    """FR-DEPLOY-2: every module web/vite.config.ts imports directly by a relative path is copied to the same
    path under / (phase C 2026-12-09: the stage lacked web/patch/excalidraw-patch.ts; `reader up` failed)."""
    web = DEPLOY.parent / "web"
    config = web / "vite.config.ts"
    # Each context source with the path it lands at (a destination ending in / takes the source's base name).
    landed = {
        src: dest + src.rsplit("/", 1)[-1] if dest.endswith("/") else dest
        for ln in CADDY_DOCKERFILE.read_text().splitlines()
        if ln.startswith("COPY web/")
        for *srcs, dest in [ln.split()[1:]]
        for src in srcs
    }
    sources = {src for src, at in landed.items() if at == "/" + src}
    imports = re.findall(r"""^import\s[^'"]*['"](\.[^'"]+)['"]""", config.read_text(encoding="utf-8"), re.M)
    assert imports, "vite.config.ts has no relative import; drop this test with its FR-DEPLOY-2 sentence"
    for spec in imports:
        found = [(config.parent / f"{spec}{e}").resolve() for e in ("", ".ts", ".mts", ".js", ".mjs")]
        target = next((c for c in found if c.is_file()), None)
        assert target is not None, f"vite.config.ts imports {spec}, which resolves to no file"
        rel = target.relative_to(DEPLOY.parent).as_posix()
        assert any(rel == s or rel.startswith(s.rstrip("/") + "/") for s in sources), (rel, sorted(sources))


requires_image_build_opt_in = pytest.mark.skipif(
    os.environ.get("READER_TEST_IMAGE_BUILD") != "1", reason="image build; set READER_TEST_IMAGE_BUILD=1",
)


@requires_docker_daemon
@requires_image_build_opt_in
def test_caddy_image_carries_the_spa() -> None:
    dockerfile, context = str(CADDY_DOCKERFILE), str(DEPLOY.parent)
    run_ok("docker", "build", "-q", "-f", dockerfile, "-t", "reader-caddy:test", context)
    try:
        listing = run_ok(
            "docker", "run", "--rm", "--network", "none", "--entrypoint", "find", "reader-caddy:test",
            "/srv/spa", "/srv/storybook", "-type", "f",
        )
        pages = {
            name: run_ok(
                "docker", "run", "--rm", "--network", "none", "--entrypoint", "cat", "reader-caddy:test",
                f"/srv/storybook/{name}",
            )
            for name in ("index.html", "iframe.html")
        }
    finally:
        run_ok("docker", "image", "rm", "reader-caddy:test")
    files = listing.split()
    assert "/srv/spa/index.html" in files
    assert any(f.startswith("/srv/spa/assets/") and f.endswith(".js") for f in files)
    assert {"/srv/storybook/index.html", "/srv/storybook/iframe.html"} <= set(files)
    assert not any("/.env" in f for f in files)
    # FR-DEPLOY-2 / FR-DEPLOY-7: the built pages' inline scripts are exactly the Storybook CSP's hashes.
    assert inline_script_hashes(pages.values()) == set(storybook_csp(CADDYFILE.read_text())["script-src"][1:])


def inline_script_hashes(pages: Any) -> set[str]:
    """CSP hash sources of every inline <script> (no src attribute) in the given HTML texts."""
    out: set[str] = set()
    for html in pages:
        for attrs, body in re.findall(r"<script(\s[^>]*)?>(.*?)</script>", html, flags=re.S):
            if re.search(r"\ssrc=", attrs or ""):
                continue
            digest = base64.b64encode(hashlib.sha256(body.encode("utf-8")).digest()).decode("ascii")
            out.add(f"'sha256-{digest}'")
    return out


def _pinned_refs() -> set[str]:
    model = render(PROFILES)
    refs = {svc["image"] for svc in model["services"].values() if "@sha256:" in svc["image"]}
    for path in (DEPLOY / "images").glob("*.Dockerfile"):
        refs |= {ln.split()[1] for ln in path.read_text().splitlines() if ln.upper().startswith("FROM ")}
    return refs


@registry
@requires_registry_opt_in
@requires_docker_daemon
def test_pinned_images_offer_arm64() -> None:
    refs = _pinned_refs()
    assert refs
    for ref in refs:
        out = run_ok("docker", "buildx", "imagetools", "inspect", ref, "--format", "{{json .Manifest}}")
        manifests = json.loads(out).get("manifests", [])
        platforms = {(m.get("platform") or {}).get("architecture") for m in manifests}
        assert "arm64" in platforms, (ref, platforms)


def _walk(node: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        found.append(node)
        for value in node.values():
            found += _walk(value)
    elif isinstance(node, list):
        for value in node:
            found += _walk(value)
    return found


def _path_upstreams(nodes: list[dict[str, Any]]) -> dict[str, set[str]]:
    """Each route with a path matcher → the upstreams of the reverse proxies inside its handlers."""
    mapping: dict[str, set[str]] = {}
    for route in nodes:
        paths = [p for m in route.get("match") or [] if isinstance(m, dict) for p in m.get("path", [])]
        dials = {
            u["dial"]
            for n in _walk(route.get("handle", []))
            if n.get("handler") == "reverse_proxy"
            for u in n.get("upstreams", [])
        }
        for path in paths:
            mapping.setdefault(path, set()).update(dials)
    return mapping


BLOCKED_RE = (  # SRV-OBS FR-OBS-9, exactly
    "(?i)^/+(?:(?:v1|gateway)(?:/|$)|mcp|(?:ajax-api|api)/+[^/]+/+mlflow/+"
    "(?:assistant|gateway|gateway-proxy)(?:/|$))"
)
# Code review round 1: deep paths, case and repeated slashes (Go's RE2 and Python agree on this regexp).
BLOCKED_PATHS = [
    "/v1/traces", "/v1", "/gateway/x", "/mcp", "/mcp/x",
    "/api/3.0/mlflow/gateway/secrets/create", "/api/3.0/mlflow/gateway/endpoints/create",
    "/ajax-api/3.0/mlflow/gateway/endpoints/create",
    "/ajax-api/3.0/mlflow/assistant/sessions/abc/stream",
    "/ajax-api/3.0/mlflow/assistant/providers/claude_code/health",
    "/ajax-api/2.0/mlflow/gateway-proxy/v1/chat", "/ajax-api/2.0/mlflow/gateway-proxy",
    "//api/3.0/mlflow/gateway/secrets/create", "/api//3.0//mlflow//gateway/x",
    "/AJAX-API/3.0/MLFLOW/Assistant/x", "/API/3.0/mlflow/GATEWAY/secrets/create", "/V1/traces",
]
OPEN_PATHS = [
    "/", "/api/2.0/mlflow/experiments/search", "/ajax-api/3.0/mlflow/traces/get", "/static-files/x.js",
    "/api/3.0/mlflow/gateways", "/v10/x",
]


@requires_docker_cli
def test_blocked_regexp_decides_the_paths() -> None:
    """FR-OBS-9's regexp on its own; the [image] edge test sends the same paths through the pinned Caddy."""
    import re

    text = CADDYFILE.read_text(encoding="utf-8")
    assert f"\t@blocked path_regexp {BLOCKED_RE}\n" in text
    blocked = re.compile(BLOCKED_RE)
    assert [p for p in BLOCKED_PATHS if not blocked.search(p)] == []
    assert [p for p in OPEN_PATHS if blocked.search(p)] == []


def _check_dashboard_site(config: dict[str, Any]) -> None:
    """FR-DEPLOY-13 / SRV-OBS FR-OBS-9: on :8443 the gate runs first, then the blocked paths answer Caddy's
    own 404 in a `handle` placed before the MLflow proxy, which strips cookies, credentials, CORS headers."""
    servers = config["apps"]["http"]["servers"]
    (site,) = [s for s in servers.values() if ":8443" in s.get("listen", [])]
    text = json.dumps(site)
    assert '"uri": "/api/obs/gate' in text.replace("?", "")  # forward_auth's rewrite to the gate
    order = [text.index(marker) for marker in ('"10.230.1.10:8000"', '"static_response"', '"mlflow:5000"')]
    assert order == sorted(order), "gate, then the blocked 404, then the MLflow proxy"
    nodes = _walk(site)
    patterns = [m["path_regexp"]["pattern"] for n in nodes for m in n.get("match", []) if "path_regexp" in m]
    assert patterns == [BLOCKED_RE]
    (blocked,) = [n for n in nodes if n.get("handler") == "static_response"]
    assert blocked.get("status_code") in (404, "404")
    (mlflow,) = [n for n in nodes if n.get("handler") == "reverse_proxy"
                 and any(u.get("dial") == "mlflow:5000" for u in n.get("upstreams", []))]
    headers = mlflow.get("headers", {})
    assert set(headers["request"]["delete"]) == {"Cookie", "Authorization"}
    assert set(headers["response"]["delete"]) == {"Set-Cookie", "Access-Control-*"}


@requires_docker_daemon
def test_caddy_adapt_in_pinned_image() -> None:
    caddy_image = _caddy_runtime_image()
    out = run_ok(
        "docker", "run", "--rm", "--network", "none",
        "-v", f"{CADDYFILE}:/etc/caddy/Caddyfile:ro",
        caddy_image, "caddy", "adapt", "--config", "/etc/caddy/Caddyfile",
    )
    config = json.loads(out)
    assert config["admin"]["listen"] == "localhost:2019"
    nodes = _walk(config)
    handlers = {n.get("handler") for n in nodes if "handler" in n}
    assert "forward_proxy" not in handlers
    proxies = [n for n in nodes if n.get("handler") == "reverse_proxy"]
    upstreams = {u["dial"] for n in proxies for u in n.get("upstreams", [])}
    # FR-DEPLOY-13 (paired SRV-OBS change): the 8443 site adds forward_auth to the api and the MLflow proxy;
    # the 8444 site (SRV-OBS FR-OBS-19) the Jaeger proxy.
    assert upstreams == {"10.230.1.10:8000", "mcp:8001", "mlflow:5000", "jaeger:16686"}
    proxied = {path: ups for path, ups in _path_upstreams(nodes).items() if ups}
    assert proxied == {
        "/api/materials/uploads": {"10.230.1.10:8000"},  # FR-DEPLOY-14: the upload's own body limit
        "/api/obs/gate": {"10.230.1.10:8000"},  # FR-DEPLOY-13 (SRV-OBS FR-OBS-9): X-Reader-Site app
        "/api/*": {"10.230.1.10:8000"},
        "/mcp": {"mcp:8001"},
    }
    _check_dashboard_site(config)
    assert any(n.get("handler") == "file_server" for n in nodes)
    assert "/index.html" in json.dumps(config), "SPA fallback (try_files) missing"
    assert '"/assets/*"' in json.dumps(config), "assets route missing"
    # FR-DEPLOY-7 (WEB-UI FR-UI-36): /storybook/* strips its prefix and serves files from /srv/storybook only.
    (storybook,) = [
        n for n in nodes
        if isinstance(n.get("match"), list)
        and any(isinstance(m, dict) and "/storybook/*" in m.get("path", []) for m in n["match"])
        and any(isinstance(h, dict) and h.get("handler") == "subroute" for h in n.get("handle", []))
    ]
    inner = _walk(storybook["handle"])
    assert {n.get("strip_path_prefix") for n in inner if n.get("handler") == "rewrite"} == {"/storybook"}
    assert {n.get("root") for n in inner if n.get("handler") == "vars"} == {"/srv/storybook"}
    handlers_inside = {n.get("handler") for n in inner if "handler" in n}
    assert handlers_inside == {"subroute", "rewrite", "vars", "file_server"}
    csps = [
        n["response"]["set"]["Content-Security-Policy"]
        for n in nodes
        if n.get("handler") == "headers" and "Content-Security-Policy" in n.get("response", {}).get("set", {})
    ]
    assert [APP_CSP] in csps
    (sb_csp,) = [c[0] for c in csps if "frame-ancestors 'self'" in c[0]]
    assert sb_csp == storybook_csp_line(CADDYFILE.read_text())
    matchers = [n["match"] for n in nodes if n.get("handler") is None and isinstance(n.get("match"), list)]
    assert [{"not": [{"path": ["/storybook/*"]}]}] in matchers
    assert [{"path": ["/storybook/*"]}] in matchers
    issuers = {i.get("module") for n in nodes for i in n.get("issuers", []) if isinstance(i, dict)}
    assert "internal" in issuers


@requires_docker_daemon
def test_postgres_base_image_uid_999() -> None:
    path = DEPLOY / "images" / "postgres.Dockerfile"
    assert path.exists(), "deploy/images/postgres.Dockerfile does not exist"
    dockerfile = path.read_text()
    base = next(ln.split()[1] for ln in dockerfile.splitlines() if ln.upper().startswith("FROM "))
    passwd = run_ok("docker", "run", "--rm", "--network", "none", "--entrypoint", "cat", base, "/etc/passwd")
    assert any(line.startswith("postgres:x:999:999:") for line in passwd.splitlines())

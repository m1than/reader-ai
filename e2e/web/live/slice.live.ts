// Live browser checks of the slice (stage 1 plus V.WEB-min, V.SRV-LESSON-min, V.KERNEL-min) against the running stack.
// Covers, by spec item: SRV-AUTH FR-AUTH-4..8, FR-AUTH-12, FR-AUTH-50, INV-AUTH-3; WEB-UI FR-UI-5/6, INV-UI-4;
// WEB-NOTEBOOK FR-NOTEBOOK-1..7; WEB-RENDER FR-RENDER-2..6, INV-RENDER-2; SRV-KERNEL FR-KERNEL-7/10; OPS-SANDBOX
// INV-SANDBOX-1/2/3; OPS-DEPLOY FR-DEPLOY-4 (the caller-port and postgres probes).
// Outside the spec gate (e2e/live): these are evidence for the live checks, not a module's Red tests.
//
// One serial session: register (no trace), then everything else under a context trace written at the end.
// Retries: none. Every wait is bounded by Playwright's expect/action timeouts or an explicit deadline.
//
// Definition-of-Done evidence (OPS-DOD FR-DOD-4, FR-DOD-10), written beside a11y.txt at the end and copied into
// out/results/ by verify-all.sh: axe.json, one entry per axe scan with the page's index template (never a concrete
// lesson id) and violation counts per impact; timings.jsonl, latency samples for cell.run (NFR-KERNEL-1's metric:
// execute_request sent to the first iopub stream, in the page's clock) and cell.reset (POST /api/kernel/reset round
// trip). Numbers and templates only: no node HTML, no test names, no output text.
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type BrowserContext, type CDPSession, type Page } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { mkdirSync, writeFileSync } from 'node:fs';
import { request as httpsRequest } from 'node:https';
import { resolve } from 'node:path';

const OFFLINE = process.env.READER_LIVE_OFFLINE === '1';
const OUT = resolve(process.env.READER_LIVE_OUT ?? 'out');
const SHOTS = resolve(OUT, 'screenshots');
mkdirSync(SHOTS, { recursive: true });

// Fixture expectations: F01 (SRV-LESSON, loaded for live-check by web_live.py) live, W01 (WEB-NOTEBOOK) offline.
const LESSON = OFFLINE
  ? { course: 'Fixture course', title: 'Fixture lesson W01: one cell of every kind', path: '/lessons/w01', heading: 'Digests', reference: null }
  : { course: 'Fixture course (synthetic)', title: 'F01 — fixture lesson (synthetic)', path: null, heading: 'Catching up', reference: 'Synthetic material F01, p. 1' };

const stackOnly = () => test.skip(OFFLINE, 'needs the running stack');

let context: BrowserContext;
let page: Page;
let cdp: CDPSession | undefined;
let authenticatorId = '';
const csp: string[] = [];
const a11y: string[] = [];

// --- Definition-of-Done evidence (OPS-DOD FR-DOD-4) ------------------------------------------------------------------
const IMPACTS = ['minor', 'moderate', 'serious', 'critical'] as const;
type Impact = (typeof IMPACTS)[number];
const axePages: { page: string; violations: Record<Impact, number> }[] = [];
const timings: { operation: string; ms: number; run: string }[] = [];
const RUN = `browser-${randomUUID()}`;
const CELL_RUN_N = 30; // the index's cell.run budget: n ≥ 30
const CELL_RESET_N = 3; // the index's cell.reset budget: n ≥ 3
// The visited path → the index's page template (spec/fixtures/OPS-DOD/operations.yaml `pages`).
const PAGE_TEMPLATES: readonly (readonly [RegExp, string])[] = [
  [/^\/$/, '/'],
  [/^\/lessons$/, '/lessons'],
  [/^\/lessons\/[^/]+$/, '/lessons/{lesson_id}'],
  [/^\/progress$/, '/progress'],
  [/^\/habit$/, '/habit'],
  [/^\/recall$/, '/recall'],
  [/^\/review\/[0-9a-f]{64}$/, '/review/{route_id}'],
];
const pageTemplate = (url: string): string => {
  const path = new URL(url).pathname;
  const hit = PAGE_TEMPLATES.find(([re]) => re.test(path));
  if (!hit) throw new Error('axe scan on a page without an index template');
  return hit[1];
};
// One axe scan: counts per impact for axe.json, the serious and critical rules for a11y.txt (report-only there).
const scan = async (name: string) => {
  const axe = await new AxeBuilder({ page }).analyze();
  const violations: Record<Impact, number> = { minor: 0, moderate: 0, serious: 0, critical: 0 };
  for (const v of axe.violations) if (v.impact && (IMPACTS as readonly string[]).includes(v.impact)) violations[v.impact as Impact] += 1;
  axePages.push({ page: pageTemplate(page.url()), violations });
  for (const v of axe.violations.filter((x) => x.impact === 'serious' || x.impact === 'critical'))
    a11y.push(`${name} ${v.impact} ${v.id}: ${v.help} (${v.nodes.length})`);
};
// Kept in the page by the init script below: per execute_request msg_id, when it was sent and when its first iopub
// stream and its execute_reply arrived (performance.now(), ms).
type KernelTimes = Record<string, { sent: number; stream?: number; reply?: number }>;
const kernelTimes = () =>
  page.evaluate(() => Object.entries((window as unknown as { __readerKernelTimes: KernelTimes }).__readerKernelTimes ?? {}));

const shot = async (name: string) => page.screenshot({ path: resolve(SHOTS, `${name}.png`), fullPage: true });

test.describe.configure({ mode: 'serial' });

test.beforeAll(async ({ browser }) => {
  context = await browser.newContext({
    // WEB-UI FR-UI-30: the live checks read the English interface whatever the host's language.
    locale: 'en-US',
    recordVideo: { dir: resolve(OUT, 'video') },
    ignoreHTTPSErrors: false,
  });
  page = await context.newPage();
  page.on('console', (m) => {
    if (m.type() === 'error' && /Content Security Policy/i.test(m.text())) csp.push(m.text().slice(0, 200));
  });
  await page.addInitScript(() => {
    document.addEventListener('securitypolicyviolation', (e) => {
      console.error(`Content Security Policy violation: ${e.violatedDirective} ${e.blockedURI}`);
    });
  });
  await page.addInitScript(() => {
    // NFR-KERNEL-1 is measured on the browser side: wrap WebSocket.send to note each execute_request, and listen on
    // the same socket for the first stream and the execute_reply whose parent is that request. Ids and times only.
    const times: Record<string, { sent: number; stream?: number; reply?: number }> = {};
    (window as unknown as { __readerKernelTimes: typeof times }).__readerKernelTimes = times;
    const watched = new WeakSet<WebSocket>();
    const send = WebSocket.prototype.send;
    WebSocket.prototype.send = function (this: WebSocket, data: Parameters<WebSocket['send']>[0]) {
      if (typeof data === 'string' && data.includes('execute_request')) {
        try {
          const m = JSON.parse(data) as { header?: { msg_type?: string; msg_id?: string } };
          if (m.header?.msg_type === 'execute_request' && m.header.msg_id) times[m.header.msg_id] = { sent: performance.now() };
        } catch {
          // not JSON: not timed
        }
      }
      if (!watched.has(this)) {
        watched.add(this);
        this.addEventListener('message', (e: MessageEvent) => {
          if (typeof e.data !== 'string' || !(e.data.includes('stream') || e.data.includes('execute_reply'))) return;
          try {
            const m = JSON.parse(e.data) as { header?: { msg_type?: string }; parent_header?: { msg_id?: string } };
            const t = times[m.parent_header?.msg_id ?? ''];
            if (!t) return;
            if (m.header?.msg_type === 'stream' && t.stream === undefined) t.stream = performance.now();
            if (m.header?.msg_type === 'execute_reply') t.reply = performance.now();
          } catch {
            // not JSON: ignored
          }
        });
      }
      return send.call(this, data);
    };
  });
  if (!OFFLINE) {
    // A platform passkey like Apple Passwords: discoverable, UV, backup-eligible and backed up (spike passkey-localhost).
    // CDP cannot hold the signature counter at 0 as iCloud does; the server accepts both (SRV-AUTH counter table).
    cdp = await context.newCDPSession(page);
    await cdp.send('WebAuthn.enable', { enableUI: false });
    const added = await cdp.send('WebAuthn.addVirtualAuthenticator', {
      options: {
        protocol: 'ctap2',
        ctap2Version: 'ctap2_1',
        transport: 'internal',
        hasResidentKey: true,
        hasUserVerification: true,
        isUserVerified: true,
        automaticPresenceSimulation: true,
        defaultBackupEligibility: true,
        defaultBackupState: true,
      },
    });
    authenticatorId = added.authenticatorId;
  }
});

test.afterAll(async () => {
  writeFileSync(resolve(OUT, 'a11y.txt'), a11y.length ? `${a11y.join('\n')}\n` : 'no serious or critical issues\n');
  writeFileSync(resolve(OUT, 'axe.json'), `${JSON.stringify(axePages, null, 2)}\n`);
  writeFileSync(resolve(OUT, 'timings.jsonl'), timings.map((t) => `${JSON.stringify(t)}\n`).join(''));
  await context.tracing.stop({ path: resolve(OUT, 'trace.zip') }).catch(() => undefined);
  await context.close();
});

test('TLS: the chain verifies against Caddy’s local root', async () => {
  stackOnly();
  const url = new URL('/api/healthz', test.info().project.use.baseURL);
  const status = await new Promise<number>((done, fail) => {
    const req = httpsRequest(url, { method: 'GET', timeout: 15_000 }, (res) => {
      res.resume();
      done(res.statusCode ?? 0);
    });
    req.on('error', fail);
    req.end();
  });
  expect(status).toBe(200);
});

test('passkey registration through the bootstrap page (learner live-check)', async () => {
  stackOnly();
  const token = process.env.READER_BOOTSTRAP_TOKEN ?? '';
  expect(token.length, 'web_live.py hands a bootstrap token').toBeGreaterThan(20);
  // The token goes in through the fragment only, never as a goto URL (call logs and errors would carry it).
  await page.goto('/api/auth/signin');
  await page.evaluate((t) => history.replaceState(null, '', `/api/auth/bootstrap#${t}`), token);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Register your passkey' })).toBeVisible();
  expect(page.url(), 'passkey.js clears the fragment').not.toContain('#');
  await page.getByRole('button', { name: 'Create your passkey' }).click(); // SRV-AUTH FR-AUTH-19 (was "Register passkey")
  await page.waitForURL((u) => u.pathname === '/', { timeout: 30_000 });
  const { credentials } = await cdp!.send('WebAuthn.getCredentials', { authenticatorId });
  expect(credentials).toHaveLength(1);
  expect(credentials[0]!.isResidentCredential).toBe(true);
  // From here on, a context trace (screenshots and DOM snapshots) is kept; the token is already gone from the page.
  await context.tracing.start({ screenshots: true, snapshots: true });
});

test('/api/me reports the learner; session cookie is __Host-, HttpOnly, Secure, SameSite', async () => {
  stackOnly();
  const me = await page.request.get('/api/me');
  expect(me.status()).toBe(200);
  const body = (await me.json()) as { handle: string; role: string };
  expect(body).toMatchObject({ handle: 'live-check', role: 'learner' });
  const cookies = await context.cookies();
  const session = cookies.filter((c) => c.name.startsWith('__Host-'));
  expect(session.length).toBeGreaterThan(0);
  for (const c of session) {
    expect(c).toMatchObject({ httpOnly: true, secure: true, path: '/' });
    expect(['Strict', 'Lax']).toContain(c.sameSite);
    expect(c.domain.startsWith('.')).toBe(false);
  }
});

test('POST without Origin is refused (403)', async ({ playwright }) => {
  stackOnly();
  const api = await playwright.request.newContext({ baseURL: test.info().project.use.baseURL, ignoreHTTPSErrors: true });
  const res = await api.post('/api/auth/signin/options', { data: {}, headers: { 'Content-Type': 'application/json' } });
  expect(res.status()).toBe(403);
  await api.dispose();
});

test('sign out, then sign in through the real page with the same passkey', async () => {
  stackOnly();
  await page.goto('/');
  // Design pass (WEB-UI FR-UI-5, FR-UI-11): Sign out is an item of the user menu.
  await page.getByRole('button', { name: /^Account menu for / }).click();
  await page.getByRole('menuitem', { name: 'Sign out' }).click();
  await page.waitForURL(/\/api\/auth\/signin$/);
  expect((await page.request.get('/api/me')).status()).toBe(401);
  await page.getByRole('button', { name: 'Sign in with a passkey' }).click();
  await page.waitForURL((u) => u.pathname === '/', { timeout: 30_000 });
  const me = await page.request.get('/api/me');
  expect(me.status()).toBe(200);
  expect(((await me.json()) as { role: string }).role).toBe('learner');
  const { credentials } = await cdp!.send('WebAuthn.getCredentials', { authenticatorId });
  expect(credentials, 'still exactly one passkey').toHaveLength(1);
  await shot('01-signed-in');
});

test('lesson list shows the fixture lesson', async () => {
  await page.goto('/lessons');
  await expect(page.getByRole('heading', { name: LESSON.course })).toBeVisible();
  // The design pass's Continue block links a published lesson a second time (WEB-UI FR-UI-6).
  await expect(page.getByRole('link', { name: LESSON.title }).first()).toBeVisible();
  await shot('02-lesson-list');
  await scan('list');
});

// WEB-UI session_revision (FR-UI-11, the axe evidence of the DoD index's session rows): the home and the session pages.
test('session pages load and pass the axe scan (WEB-SESSION home, progress, habit, recall)', async () => {
  for (const [path, name] of [['/', 'home'], ['/progress', 'progress'], ['/habit', 'habit'], ['/recall', 'recall']] as const) {
    await page.goto(path);
    await expect(page.locator('main#content')).toBeVisible();
    await scan(name);
  }
});

test('lesson renders: markdown, references, open finding', async () => {
  // The session pages' test leaves the page on /recall; the lesson link is on the list (WEB-UI session_revision).
  await page.goto('/lessons');
  await page.getByRole('link', { name: LESSON.title }).first().click();
  if (LESSON.path) await expect(page).toHaveURL(new RegExp(`${LESSON.path}$`));
  await expect(page.getByRole('heading', { name: LESSON.heading })).toBeVisible();
  if (OFFLINE) {
    await expect(page.locator('.katex').first()).toBeVisible();
    await expect(page.locator('pre.shiki').first()).toBeVisible();
  }
  if (LESSON.reference) await expect(page.getByText(LESSON.reference).first()).toBeVisible();
  // The design pass shows an open finding as the open cell's warning callout (WEB-NOTEBOOK FR-NOTEBOOK-3).
  await expect(page.locator('.cell[data-kind="open"] .callout[data-tone="warning"]').first()).toBeVisible();
  await expect(page.getByRole('link', { name: /open finding/ })).toBeVisible();
  await shot('03-lesson');
  await scan('lesson');
});

// --- Notebook (SRV-KERNEL relay, OPS-SANDBOX kernel) ---------------------------------------------------------------
const lab = () => page.locator('.lab').first();
// Design pass (WEB-NOTEBOOK FR-NOTEBOOK-9): the lab is a CodeMirror editor ("Lab 1 code", contenteditable in a shadow
// root that Playwright's locators pierce); the plain text area shows only until it has loaded.
const runCode = async (code: string) => {
  const editor = lab().locator('.cm-content');
  await expect(editor).toBeVisible({ timeout: 30_000 });
  await editor.click();
  await page.keyboard.press('ControlOrMeta+a');
  await page.keyboard.insertText(code);
  await lab().getByRole('button', { name: 'Run', exact: true }).click();
};
const outputs = () => lab().locator('.outputs');
const state = (label: string, timeout = 60_000) => expect(lab().getByText(label, { exact: true })).toBeVisible({ timeout });

test('cell runs: print(1) outputs 1', async () => {
  stackOnly();
  await runCode('print(1)');
  await state('done', 90_000); // first run includes the first-use kernel reset (SRV-KERNEL FR-KERNEL-9)
  await expect(outputs()).toContainText('1');
  await shot('04-cell-output');
});

// SRV-AUTH FR-AUTH-50 (roadmap stage 4: `/api/health` reports `.kernel == "ok"`): after the first run the learner's
// kernel is served; without the session cookie the same route says only the status.
test('/api/health reports the learner’s kernel ok', async ({ playwright }) => {
  stackOnly();
  const res = await page.request.get('/api/health');
  expect(res.status()).toBe(200);
  expect(res.headers()['cache-control']).toBe('no-store');
  expect(await res.json()).toEqual({ status: 'ok', kernel: 'ok' });
  const anonymous = await playwright.request.newContext({ baseURL: test.info().project.use.baseURL, ignoreHTTPSErrors: true });
  try {
    const bare = await anonymous.get('/api/health');
    expect(bare.status()).toBe(200);
    expect(await bare.json()).toEqual({ status: 'ok' });
  } finally {
    await anonymous.dispose();
  }
});

test('cell.run latency: 30 print(1) runs on the warm kernel, execute_request to first stream', async () => {
  stackOnly();
  test.setTimeout(5 * 60_000);
  for (let i = 0; i < CELL_RUN_N; i += 1) {
    const before = new Set((await kernelTimes()).map(([id]) => id));
    await runCode('print(1)');
    // This run's own request, finished: its execute_reply frees the cell's slot (kernel.ts) before the next Run,
    // and its stream arrived (iopub and shell are not ordered against each other, so wait for both).
    let mine: KernelTimes[string] | undefined;
    await expect
      .poll(async () => {
        mine = (await kernelTimes())
          .find(([id, t]) => !before.has(id) && t.reply !== undefined && t.stream !== undefined)?.[1];
        return mine !== undefined;
      }, { timeout: 30_000 })
      .toBe(true);
    timings.push({ operation: 'cell.run', ms: Math.round(mine!.stream! - mine!.sent), run: RUN });
  }
  await state('done');
  await expect(outputs()).toContainText('1');
});

test('math and code render in kernel outputs (KaTeX, Shiki)', async () => {
  stackOnly();
  await runCode(
    'from IPython.display import Latex, Markdown, display\n' +
      "display(Latex(r'$\\frac{a}{b}$'))\n" +
      "display(Markdown('```python\\nx = 1\\n```'))",
  );
  await state('done');
  await expect(outputs().locator('.katex').first()).toBeVisible();
  await expect(outputs().locator('pre.shiki').first()).toBeVisible();
  await shot('05-rendered-outputs');
});

test('HTML and SVG outputs are shown as text, never parsed', async () => {
  stackOnly();
  await runCode(
    'from IPython.display import HTML, SVG, display\n' +
      'display(HTML(\'<b id="e2e-html">bold</b><img src=x onerror="document.title=1">\'))\n' +
      'display({"image/svg+xml": \'<svg xmlns="http://www.w3.org/2000/svg" id="e2e-svg"><script>document.title=2</script></svg>\'}, raw=True)',
  );
  await state('done');
  await expect(page.locator('#e2e-html')).toHaveCount(0);
  await expect(page.locator('#e2e-svg')).toHaveCount(0);
  await expect(page.locator('img[src^="blob:"]')).toHaveCount(0);
  expect(await page.title()).not.toMatch(/^[12]$/);
});

test('an error ends the cell in error', async () => {
  stackOnly();
  await runCode('raise ValueError("e2e")');
  await state('error');
  await expect(outputs()).toContainText('ValueError');
});

test('interrupt a busy loop', async () => {
  stackOnly();
  await runCode('while True:\n    pass');
  await state('running', 15_000);
  await lab().getByRole('button', { name: 'Interrupt' }).click();
  await state('interrupted', 30_000);
});

test('sandbox: no egress, no secrets, no tokens in the environment', async () => {
  stackOnly();
  await runCode(
    'import os, socket\n' +
      'def probe(host, port):\n' +
      '    try:\n' +
      '        socket.create_connection((host, port), timeout=3).close(); return "open"\n' +
      '    except Exception as e:\n' +
      '        return type(e).__name__\n' +
      'print("egress-1.1.1.1", probe("1.1.1.1", 443))\n' +
      'print("api-8000", probe("api", 8000))\n' +
      'print("postgres-5432", probe("postgres", 5432))\n' +
      'print("secrets-dir", os.path.exists("/run/secrets"))\n' +
      'bad = [k for k in os.environ if any(w in k.upper() for w in ("TOKEN", "SECRET", "PASSWORD", "KEY"))]\n' +
      'print("env-suspects", sorted(bad))',
  );
  await state('done');
  const text = (await outputs().innerText()).replace(/\s+/g, ' ');
  expect(text).not.toMatch(/egress-1\.1\.1\.1 open/);
  expect(text).not.toMatch(/api-8000 open/);
  expect(text).toMatch(/postgres-5432 \w+/);
  expect(text).not.toMatch(/postgres-5432 open/);
  expect(text).toContain('secrets-dir False');
  expect(text).toContain('env-suspects []');
});

// OPS-DEPLOY FR-DEPLOY-4 (roadmap stage 4): a lab cannot connect to any TCP port of its kernel's declared caller (api;
// the worker is the caller of kernel-verify and kernel-agent only, so from a learner's kernel it must not resolve)
// nor of postgres. Every port 1–65535 of every address each name resolves to, 512 connects at a time with a 0.5 s
// timeout, under one 50 s deadline: the relay interrupts any execution at 60 s (SRV-KERNEL FR-KERNEL-10), so a scan
// that runs out of time reports fewer attempts than ports and fails here instead of passing. A positive control first:
// the same scanner must find a listener the cell opens on its own loopback. Under the Docker runtime the kernel has a
// resolver (Docker's embedded DNS), so `api` must resolve; a kernel with no nameserver at all (runtime B, ADR-0042,
// `--no-dns`) may leave it unresolved, and B's reach is OPS-SANDBOX INV-SANDBOX-1 [vm]'s. Names, counts and port
// numbers only.
test('sandbox: no port of the kernel’s declared caller or postgres is reachable', async () => {
  stackOnly();
  test.setTimeout(3 * 60_000);
  await runCode(
    'import asyncio, socket, time\n' +
      'deadline = time.monotonic() + 50\n' +
      'async def scan(addrs, ports, width=512, timeout=0.5):\n' +
      '    todo, found, tried = iter([(a, p) for a in addrs for p in ports]), [], [0]\n' +
      '    async def worker():\n' +
      '        for a, p in todo:\n' +
      '            if time.monotonic() > deadline:\n' +
      '                return\n' +
      '            tried[0] += 1\n' +
      '            try:\n' +
      '                _, w = await asyncio.wait_for(asyncio.open_connection(a, p), timeout)\n' +
      '                w.close(); found.append(p)\n' +
      '            except Exception:\n' +
      '                pass\n' +
      '    await asyncio.gather(*(worker() for _ in range(width)))\n' +
      '    return tried[0], sorted(found)\n' +
      'def resolve(host):\n' +
      '    try:\n' +
      '        return sorted({ai[4][0] for ai in socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)})\n' +
      '    except socket.gaierror:\n' +
      '        return None\n' +
      'def nameservers():\n' +
      '    try:\n' +
      '        with open("/etc/resolv.conf") as f:\n' +
      '            return sum(1 for line in f if line.split()[:1] == ["nameserver"])\n' +
      '    except OSError:\n' +
      '        return 0\n' +
      't0 = time.monotonic()\n' +
      'server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)\n' +
      'port = server.sockets[0].getsockname()[1]\n' +
      'window = range(max(1, port - 100), min(65536, port + 101))\n' +
      'tried, found = await scan(["127.0.0.1"], window)\n' +
      'server.close()\n' +
      'print("control", "found" if port in found else "missed", f"tried={tried}/{len(window)}")\n' +
      'print("nameservers", nameservers())\n' +
      'for host in ("api", "worker", "postgres"):\n' +
      '    addrs = resolve(host)\n' +
      '    if addrs is None:\n' +
      '        print(f"scan-{host} unresolved")\n' +
      '        continue\n' +
      '    tried, found = await scan(addrs, range(1, 65536))\n' +
      '    print(f"scan-{host} tried={tried}/{65535 * len(addrs)} open={found}")\n' +
      'print("elapsed", round(time.monotonic() - t0, 1))',
  );
  await state('done', 70_000);
  const text = (await outputs().innerText()).replace(/\s+/g, ' ');
  const control = /control (found|missed) tried=(\d+)\/(\d+)/.exec(text);
  expect(control?.[1], 'the scanner finds a listener on its own loopback').toBe('found');
  expect(control?.[2]).toBe(control?.[3]);
  const servers = Number(/nameservers (\d+)/.exec(text)?.[1] ?? 'NaN');
  expect(Number.isInteger(servers)).toBe(true);
  const scans = new Map([...text.matchAll(/scan-(\w+) (unresolved|tried=(\d+)\/(\d+) open=\[([^\]]*)\])/g)].map((m) => [m[1], m]));
  expect([...scans.keys()].sort()).toEqual(['api', 'postgres', 'worker']);
  for (const [host, m] of scans) {
    if (m[2] === 'unresolved') continue;
    expect(m[3], `${host}: every port of every address attempted before the deadline`).toBe(m[4]);
    expect(Number(m[4])).toBeGreaterThanOrEqual(65535);
    expect(m[5], `${host}: no open port`).toBe('');
  }
  // With a resolver (Docker), the caller must resolve, so the scan above ran; without one (runtime B) it cannot.
  if (servers > 0) expect(scans.get('api')?.[2]).not.toBe('unresolved');
  expect(scans.get('worker')?.[2]).toBe('unresolved');
  console.log(`caller-port scan: ${/elapsed ([\d.]+)/.exec(text)?.[1] ?? '?'} s, nameservers ${servers}`);
});

test('reset with confirmation, then the cell runs again', async () => {
  stackOnly();
  // The design pass moved Reset kernel into the toolbar's "More lesson actions" menu (WEB-NOTEBOOK FR-NOTEBOOK-7).
  const more = page.getByRole('button', { name: 'More lesson actions' });
  await more.click();
  await page.getByRole('menuitem', { name: /Reset kernel/ }).click();
  await expect(page.getByRole('dialog')).toContainText('Reset the kernel?');
  await page.getByRole('button', { name: 'Reset', exact: true }).click();
  await expect(page.getByRole('dialog')).toBeHidden({ timeout: 60_000 });
  await more.click();
  await expect(page.getByRole('menuitem', { name: /Reset kernel/ })).toBeEnabled({ timeout: 60_000 });
  await page.keyboard.press('Escape');
  await runCode('print(2)');
  await state('done', 90_000);
  await expect(outputs()).toContainText('2');
});

test('cell.reset latency: 3 resets, POST /api/kernel/reset round trip', async () => {
  stackOnly();
  test.setTimeout(5 * 60_000);
  const more = page.getByRole('button', { name: 'More lesson actions' });
  for (let i = 0; i < CELL_RESET_N; i += 1) {
    await more.click();
    await page.getByRole('menuitem', { name: /Reset kernel/ }).click();
    await expect(page.getByRole('dialog')).toContainText('Reset the kernel?');
    const answered = page.waitForResponse(
      (r) => r.request().method() === 'POST' && new URL(r.url()).pathname === '/api/kernel/reset',
      { timeout: 60_000 },
    );
    const t0 = Date.now();
    await page.getByRole('button', { name: 'Reset', exact: true }).click();
    const res = await answered;
    const ms = Date.now() - t0;
    expect(res.ok(), `reset ${i + 1} answered 2xx`).toBe(true);
    timings.push({ operation: 'cell.reset', ms, run: RUN });
    await expect(page.getByRole('dialog')).toBeHidden({ timeout: 60_000 });
    await more.click();
    await expect(page.getByRole('menuitem', { name: /Reset kernel/ })).toBeEnabled({ timeout: 60_000 });
    await page.keyboard.press('Escape');
  }
});

test('Run all runs the lesson’s labs from their original source', async () => {
  stackOnly();
  await page.getByRole('button', { name: 'Run all' }).click();
  await state('done', 90_000);
  // F01's lab prints attacker_success(0.1, 5) and (0.3, 5), rounded to 7 places (Nakamoto 2008, section 11).
  // F01 has one lab, so "Run all stops on the first error" is covered by the WEB-NOTEBOOK vectors, not here.
  await expect(outputs()).toContainText('0.0009137 0.1773523');
});

test('no Content-Security-Policy violation during the whole session', async () => {
  expect(csp).toEqual([]);
});

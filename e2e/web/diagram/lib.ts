// WEB-DIAGRAM [browser] support: the harness at /__diagram__/ (WEB-UI's test server, production CSP), the violation
// and network capture, the stubbed learner-event route, and pointer helpers over the canvases' handles.
import type { Page, Request } from '@playwright/test';

/** The test server's origin (web/playwright.config.ts: 4173; another port when a parallel run holds it). */
export const ORIGIN = process.env.DIAGRAM_E2E_ORIGIN ?? 'http://127.0.0.1:4173';

export interface Capture {
  /** `securitypolicyviolation` events, as "directive blocked-uri". */
  violations: () => Promise<string[]>;
  /** Requests and WebSockets to any other origin. */
  foreign: string[];
  /** Every same-origin request with its status and content type. */
  requests: { url: string; status: number; type: string }[];
  /** Bodies posted to /api/learner/events. */
  events: unknown[];
}

/** Install the capture before the page loads, then open a harness case. */
export const openCase = async (page: Page, name: string, opts: { ui?: 'en' | 'ru' } = {}): Promise<Capture> => {
  const cap: Capture = {
    violations: async () => page.evaluate(() => (window as unknown as { __csp: string[] }).__csp ?? []),
    foreign: [],
    requests: [],
    events: [],
  };
  await page.addInitScript(() => {
    const w = window as unknown as { __csp: string[] };
    w.__csp = [];
    document.addEventListener('securitypolicyviolation', (e) => w.__csp.push(`${e.effectiveDirective} ${e.blockedURI}`), true);
  });
  const track = (r: Request) => {
    if (!r.url().startsWith(ORIGIN) && !r.url().startsWith('data:') && !r.url().startsWith('blob:')) cap.foreign.push(r.url());
  };
  page.on('request', track);
  page.on('websocket', (ws) => {
    if (!ws.url().startsWith(ORIGIN.replace('http', 'ws'))) cap.foreign.push(ws.url());
  });
  page.on('response', async (r) => {
    if (r.url().startsWith(ORIGIN)) cap.requests.push({ url: r.url(), status: r.status(), type: (await r.headerValue('content-type')) ?? '' });
  });
  await page.route('**/api/learner/events', async (route) => {
    cap.events.push(route.request().postDataJSON());
    await route.fulfill({ status: 200, contentType: 'application/json', body: '{"results":[{"id":null,"status":"refused","code":"event_invalid"}]}' });
  });
  await page.goto(`/__diagram__/?case=${name}${opts.ui === 'ru' ? '&ui=ru' : ''}`);
  return cap;
};

/** Wait until every mounted canvas of the page is ready (its handle exposed and its fonts settled). */
export const ready = async (page: Page, keys: string[]) => {
  await page.waitForFunction((ks) => ks.every((k) => (window as unknown as { __diagram?: Record<string, unknown> }).__diagram?.[k] !== undefined), keys);
  await page.evaluate(async () => {
    await document.fonts.ready;
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  });
};

type Handle = { elements: () => { id: string; type: string; isDeleted?: boolean; link?: string | null; x: number; y: number; locked?: boolean }[]; centre: (id: string) => { x: number; y: number } | null };

/** The live elements of a mount's scene. */
export const elements = (page: Page, key: string) =>
  page.evaluate((k) => {
    const h = (window as unknown as { __diagram: Record<string, Handle> }).__diagram[k] as Handle;
    return h.elements().filter((e) => e.isDeleted !== true).map((e) => ({ id: e.id, type: e.type, link: e.link ?? null, x: e.x, y: e.y, locked: e.locked ?? false }));
  }, key);

/** The viewport centre of an element of a mount. */
export const centre = async (page: Page, key: string, id: string) => {
  const c = await page.evaluate(([k, i]) => (window as unknown as { __diagram: Record<string, Handle> }).__diagram[k as string]?.centre(i as string) ?? null, [key, id]);
  if (c === null) throw new Error(`no element ${id} in ${key}`);
  return c;
};

/** The canvas container of a mount. */
export const box = (page: Page, key: string) => page.locator(`[data-case-mount="${key}"] [data-diagram-canvas]`).first();

/** Add a pair with the keyboard form of a mount. */
export const addByKeyboard = async (page: Page, key: string, from: string, to: string) => {
  const m = page.locator(`[data-case-mount="${key}"]`);
  await m.getByLabel('From', { exact: true }).selectOption(from);
  await m.getByLabel('To', { exact: true }).selectOption(to);
  await m.getByRole('button', { name: 'Add arrow' }).click();
};

/** Draw an arrow on a mount's canvas from one node's centre to another's with the arrow tool. */
export const drawArrow = async (page: Page, key: string, fromId: string, toId: string) => {
  await box(page, key).scrollIntoViewIfNeeded();
  // centre() refreshes the package's page offsets; let that state commit before the pointer moves.
  await centre(page, key, fromId);
  await page.waitForTimeout(150);
  const a = await centre(page, key, fromId);
  const b = await centre(page, key, toId);
  await box(page, key).locator('.excalidraw').first().focus();
  await page.keyboard.press('a');
  await page.mouse.move(a.x, a.y);
  await page.mouse.down();
  await page.mouse.move((a.x + b.x) / 2, (a.y + b.y) / 2, { steps: 4 });
  await page.mouse.move(b.x, b.y, { steps: 4 });
  await page.mouse.up();
  // No Escape here: right after pointer up it finalises the arrow before its bindings are written.
  await page.waitForTimeout(100);
};

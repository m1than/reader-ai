// @trace FR-DIAGRAM-14 VEC-DIAGRAM-4
// The built page under the production CSP: VEC-DIAGRAM-4's diagrams in each role and the graph item raise no
// securitypolicyviolation and reach no other origin while they load, while each view is completed or drawn, while the
// graph item is answered by canvas and by keyboard, and during the paste, drop, shortcut and menu interactions; a
// positive control (one injected data: image) raises exactly one violation. The app's lesson page: Rework row 6.
import { expect, test, type Locator, type Page } from '@playwright/test';
import { addByKeyboard, box, BUILD_DIRS, drawArrow, elements, openCase, ORIGIN, ready, requestedFiles, rowFiles } from './lib';

const KEYS = ['d01-cache', 'd01-water', 'd01-sets', 'graph'];
const PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';

// FR-DIAGRAM-14's request check (WEB-UI FR-UI-9 as revised): no request names a build file that holds a site of
// DATA_URL_SITES rows 3 to 11 (rowFiles reads them from the build directory under test; an empty set throws).
const noRowFileRequested = (urls: string[], build: keyof typeof BUILD_DIRS) => expect(requestedFiles(urls, rowFiles(BUILD_DIRS[build]))).toEqual([]);

// The entry points of the accepted data: sites, each tried on a canvas: a Mermaid flowchart text pasted, HTML that
// holds an <img> pasted, the context menu's Paste, a `9` press, a PNG dropped, and the command-palette shortcut with
// its "Mermaid to Excalidraw" entry if the palette opens.
const entryPoints = async (page: Page, target: Locator) => {
  const paste = (type: string, data: string) =>
    target.evaluate((el, p) => {
      const dt = new DataTransfer();
      dt.setData(p.type, p.data);
      (el as HTMLElement).focus();
      el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
    }, { type, data });
  await target.focus();
  await paste('text/plain', 'flowchart TD\n  A[Start] --> B{Choice}\n  B --> C[End]');
  await paste('text/html', '<p>text</p><img src="https://example.invalid/x.png">');
  await target.scrollIntoViewIfNeeded();
  const rect = (await target.boundingBox())!;
  await page.mouse.click(rect.x + rect.width - 60, rect.y + rect.height - 100);
  await page.mouse.click(rect.x + rect.width - 60, rect.y + rect.height - 100, { button: 'right' });
  const item = page.locator('.context-menu').getByText('Paste', { exact: true });
  if (await item.first().isVisible()) await item.first().click();
  await page.keyboard.press('Escape');
  await target.focus();
  await page.keyboard.press('9');
  await target.evaluate((el, png) => {
    const dt = new DataTransfer();
    dt.items.add(new File([Uint8Array.from(atob(png), (c) => c.charCodeAt(0))], 'x.png', { type: 'image/png' }));
    const r = el.getBoundingClientRect();
    const at = { clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, bubbles: true, cancelable: true, dataTransfer: dt };
    el.dispatchEvent(new DragEvent('dragover', at));
    el.dispatchEvent(new DragEvent('drop', at));
  }, PNG);
  const palette = page.locator('.command-palette-dialog');
  for (const key of ['ControlOrMeta+/', 'ControlOrMeta+Shift+p', 'ControlOrMeta+k']) {
    await target.focus();
    await page.keyboard.press(key);
    if (await palette.isVisible()) {
      await page.keyboard.type('Mermaid');
      const entry = palette.getByText('Mermaid to Excalidraw');
      if (await entry.count()) await entry.first().click();
      await page.keyboard.press('Escape');
    }
  }
  // let any lazy import the entry points started settle before the request log is read
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(1000);
};

test('the harness with every role and the graph item raises no violation and no foreign request', async ({ page }) => {
  const cap = await openCase(page, 'all');
  await ready(page, KEYS);
  // the none role opens on demand
  await page.getByRole('button', { name: 'Show diagram' }).click();
  await ready(page, [...KEYS, 'd01-max']);

  // completion: type the label, draw the missing edge, check
  const water = page.locator('[data-case-mount="d01-water"]');
  await water.getByLabel(/Missing label/).fill('Осадки');
  await drawArrow(page, 'd01-water', 'dia:synthetic-water/rain', 'dia:synthetic-water/river');
  await expect(water.locator('.diagram-form li')).toHaveCount(1);
  await water.getByRole('button', { name: 'Check' }).click();
  await expect(water.getByText(/missing, .* reversed, .* extra/)).toBeVisible();

  // draw: by canvas and by keyboard, then check
  const sets = page.locator('[data-case-mount="d01-sets"]');
  await drawArrow(page, 'd01-sets', 'dia:synthetic-sets/sets', 'dia:synthetic-sets/pairs');
  await addByKeyboard(page, 'd01-sets', 'pairs', 'rel');
  await expect(sets.locator('.diagram-form li')).toHaveCount(2);
  await sets.getByRole('button', { name: 'Check' }).click();
  await expect(sets.getByText('2 missing, 0 reversed, 0 extra')).toBeVisible();

  // graph item: canvas and keyboard
  const graph = page.locator('[data-case-mount="graph"]');
  await drawArrow(page, 'graph', 'dia:synthetic-graph/sun', 'dia:synthetic-graph/heat');
  await expect(graph.locator('.diagram-form li')).toHaveCount(1);
  await addByKeyboard(page, 'graph', 'heat', 'vapour');
  await addByKeyboard(page, 'graph', 'heat', 'wind');
  await graph.getByRole('button', { name: 'Submit' }).click();
  await expect(graph.getByText('Correct.')).toBeVisible();

  // paste, drop and blocked shortcuts on a canvas
  await box(page, 'd01-sets').locator('.excalidraw').first().focus();
  for (const key of ['Control+v', 'Control+Shift+v', 'Control+o', 'Control+s', 'Control+Shift+e', 'Meta+k', 'Control+k', '?', 'f', '9', 'k'])
    await page.keyboard.press(key);
  await page.keyboard.press('Escape');

  expect(await cap.violations()).toEqual([]);
  expect(cap.foreign).toEqual([]);
  noRowFileRequested(cap.urls, 'harness');
  // the events posted carry ids and pairs only
  const kinds = cap.events.flatMap((b) => (b as { events: { kind: string }[] }).events.map((e) => e.kind));
  expect(kinds.filter((k) => k === 'diagram_shown')).toHaveLength(4);
  expect(kinds.filter((k) => k === 'diagram_drawn')).toHaveLength(2);
  expect((await elements(page, 'graph')).filter((e) => e.type === 'arrow')).toHaveLength(3);
});

test('a positive control on the same page raises exactly one violation', async ({ page }) => {
  const cap = await openCase(page, 'worked');
  await ready(page, ['d01-cache']);
  await page.evaluate(() => {
    const img = document.createElement('img');
    img.src = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';
    document.body.append(img);
  });
  await expect.poll(cap.violations).toHaveLength(1);
  expect((await cap.violations())[0]).toMatch(/^img-src data/);
});

// Lesson A1 of the test server (WEB-UI) carries VEC-DIAGRAM-4's cells and graph check, and its open body gives the roles
// of spec/fixtures/WEB-DIAGRAM/lesson.json (`_roles`: worked, completion, draw, none).
const LESSON = 'a1000000-0000-4000-8000-000000000001';

test("the app's lesson page with VEC-DIAGRAM-4: a diagram viewed, completed and drawn and a graph item answered raise no violation", async ({ page }) => {
  await page.addInitScript(() => {
    const w = window as unknown as { __csp: string[] };
    w.__csp = [];
    document.addEventListener('securitypolicyviolation', (e) => w.__csp.push(`${e.effectiveDirective} ${e.blockedURI}`), true);
  });
  const foreign: string[] = [];
  page.on('request', (r) => {
    if (!r.url().startsWith(ORIGIN) && !r.url().startsWith('data:') && !r.url().startsWith('blob:')) foreign.push(r.url());
  });
  page.on('websocket', (ws) => {
    if (!ws.url().startsWith(ORIGIN.replace('http', 'ws'))) foreign.push(ws.url());
  });
  const urls: string[] = [];
  page.on('request', (r) => urls.push(r.url()));
  const kinds: string[] = [];
  page.on('request', (r) => {
    if (r.method() === 'POST' && new URL(r.url()).pathname === '/api/learner/events') kinds.push((r.postDataJSON() as { kind: string; events?: { kind: string }[] }).events?.[0]?.kind ?? '');
  });
  const cell = (id: string) => page.locator(`[data-cell-id="${id}"]`);
  const diagram = (id: string) => cell(id).locator('[data-diagram-canvas]').first();
  const add = async (id: string, from: string, to: string) => {
    await cell(id).getByLabel('From', { exact: true }).selectOption(from);
    await cell(id).getByLabel('To', { exact: true }).selectOption(to);
    await cell(id).getByRole('button', { name: 'Add arrow' }).click();
  };

  await page.goto(`/lessons/${LESSON}`);
  // worked, completion and draw views load; the none role opens on demand
  for (const id of ['d01-cache', 'd01-water', 'd01-sets']) await expect(diagram(id)).toBeVisible({ timeout: 20_000 });
  await cell('d01-max').getByRole('button', { name: 'Show diagram' }).click();
  await expect(diagram('d01-max')).toBeVisible({ timeout: 20_000 });
  await page.evaluate(async () => {
    await document.fonts.ready;
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  });

  // completion: type the label, add the missing edge, check
  const water = cell('d01-water');
  await water.getByLabel(/Missing label/).fill('Осадки');
  await add('d01-water', 'rain', 'river');
  await water.getByRole('button', { name: 'Check' }).click();
  await expect(water.getByText(/missing, .* reversed, .* extra/)).toBeVisible();

  // draw: two arrows by the keyboard form, then check
  const sets = cell('d01-sets');
  await add('d01-sets', 'sets', 'pairs');
  await add('d01-sets', 'pairs', 'rel');
  await sets.getByRole('button', { name: 'Check' }).click();
  await expect(sets.getByText(/missing, .* reversed, .* extra/)).toBeVisible();

  // graph item: three arrows by the keyboard form, then submit
  const graph = cell('d01-check');
  await expect(graph.getByRole('button', { name: 'Submit' })).toBeVisible({ timeout: 20_000 });
  await add('d01-check', 'sun', 'heat');
  await add('d01-check', 'heat', 'vapour');
  await add('d01-check', 'heat', 'wind');
  await graph.getByRole('button', { name: 'Submit' }).click();
  await expect(graph.getByRole('status').first()).toBeVisible();

  // the canvases take keys: paste, blocked shortcuts and the lesson's own `f` do nothing
  await diagram('d01-sets').locator('.excalidraw').first().focus();
  for (const key of ['Control+v', 'Control+Shift+v', 'Control+o', 'Control+s', 'Control+k', '?', 'f', '9', 'k']) await page.keyboard.press(key);
  await page.keyboard.press('Escape');

  expect(await page.evaluate(() => (window as unknown as { __csp: string[] }).__csp)).toEqual([]);
  expect(foreign).toEqual([]);
  noRowFileRequested(urls, 'app');
  // the diagram events of the viewed views and the graph answer reached the poster
  expect(kinds.filter((k) => k === 'diagram_shown').length).toBeGreaterThanOrEqual(4);
  expect(kinds).toContain('answer');
});

// FR-DIAGRAM-14's request check over the entry points of the accepted data: sites (WEB-UI FR-UI-9 as revised).
test('the entry points raise no violation and request no file that holds a DATA_URL_SITES row 3-11 site: harness', async ({ page }) => {
  const cap = await openCase(page, 'draw');
  await ready(page, ['d01-sets']);
  await entryPoints(page, box(page, 'd01-sets').locator('.excalidraw').first());
  expect(await cap.violations()).toEqual([]);
  expect(cap.foreign).toEqual([]);
  noRowFileRequested(cap.urls, 'harness');
});

test("the entry points raise no violation and request no file that holds a DATA_URL_SITES row 3-11 site: the app's lesson page", async ({ page }) => {
  await page.addInitScript(() => {
    const w = window as unknown as { __csp: string[] };
    w.__csp = [];
    document.addEventListener('securitypolicyviolation', (e) => w.__csp.push(`${e.effectiveDirective} ${e.blockedURI}`), true);
  });
  const urls: string[] = [];
  page.on('request', (r) => urls.push(r.url()));
  await page.goto(`/lessons/${LESSON}`);
  const canvas = page.locator('[data-cell-id="d01-sets"] [data-diagram-canvas]').first();
  await expect(canvas).toBeVisible({ timeout: 20_000 });
  await entryPoints(page, canvas.locator('.excalidraw').first());
  expect(await page.evaluate(() => (window as unknown as { __csp: string[] }).__csp)).toEqual([]);
  expect(urls.filter((u) => !u.startsWith(ORIGIN) && !u.startsWith('data:') && !u.startsWith('blob:'))).toEqual([]);
  noRowFileRequested(urls, 'app');
});

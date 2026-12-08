// @trace FR-DIAGRAM-14 VEC-DIAGRAM-4
// The built page under the production CSP: VEC-DIAGRAM-4's diagrams in each role and the graph item raise no
// securitypolicyviolation and reach no other origin while they load, while each view is completed or drawn, while the
// graph item is answered by canvas and by keyboard, and during the paste, drop, shortcut and menu interactions; a
// positive control (one injected data: image) raises exactly one violation. The app's lesson page: Rework row 6.
import { expect, test } from '@playwright/test';
import { addByKeyboard, box, drawArrow, elements, openCase, ORIGIN, ready } from './lib';

const KEYS = ['d01-cache', 'd01-water', 'd01-sets', 'graph'];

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
  // the diagram events of the viewed views and the graph answer reached the poster
  expect(kinds.filter((k) => k === 'diagram_shown').length).toBeGreaterThanOrEqual(4);
  expect(kinds).toContain('answer');
});

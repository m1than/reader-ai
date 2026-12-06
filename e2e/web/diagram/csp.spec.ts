// @trace FR-DIAGRAM-14 VEC-DIAGRAM-4
// The built page under the production CSP: VEC-DIAGRAM-4's diagrams in each role and the graph item raise no
// securitypolicyviolation and reach no other origin while they load, while each view is completed or drawn, while the
// graph item is answered by canvas and by keyboard, and during the paste, drop, shortcut and menu interactions; a
// positive control (one injected data: image) raises exactly one violation. The app's lesson page: Rework row 6.
import { expect, test } from '@playwright/test';
import { addByKeyboard, box, drawArrow, elements, openCase, ready } from './lib';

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

test.fixme("the app's lesson page with VEC-DIAGRAM-4 (WEB-NOTEBOOK's diagram slot, ADR-0047 Rework row 6)", async () => {
  // Runs when WEB-NOTEBOOK renders DiagramView in explain and tradeoff cells and GraphAnswer among the answer controls:
  // WEB-UI's test server stubs the revision route with VEC-DIAGRAM-4 and, until row 4, every role worked; the same
  // scenarios as above against /lessons/<id>, plus the lab editor and the tutor box under the same capture.
});

// @trace FR-DIAGRAM-9
// The in-session guard in the built page: a view in each role at rest after the fonts and the re-measure makes 0
// guard updates; "Add link" with a URL to another origin, "Wrap selection in frame" and "Unlock all" followed by
// deleting a given node and a shown edge leave no link, no frame, every given node and shown edge in place, no anchor
// with an href in the canvas container, 0 requests to another origin and 0 violations.
import { expect, test } from '@playwright/test';
import { box, centre, elements, openCase, ready } from './lib';

for (const [name, key] of [['worked', 'd01-cache'], ['completion', 'd01-water'], ['draw', 'd01-sets'], ['graph', 'graph']] as const) {
  test(`${name} at rest makes the guard update nothing`, async ({ page }) => {
    await openCase(page, name);
    await ready(page, [key]);
    await page.waitForTimeout(800);
    await expect(page.locator(`[data-case-mount="${key}"] [data-diagram-canvas]`).first()).toHaveAttribute('data-guard-updates', '0');
  });
}

// Code review round 1: the label editor dropped a given node's label entry and bound a second label; a long second
// label then made the guard give the canvas up.
for (const [name, key, node] of [['draw', 'd01-sets', 'sets'], ['completion', 'd01-water', 'river'], ['graph', 'graph', 'wind']] as const) {
  test(`${name}: editing a given node's label through the package's editor leaves one label, the original`, async ({ page }) => {
    const cap = await openCase(page, name);
    await ready(page, [key]);
    const diagram = key === 'graph' ? 'dia:synthetic-graph' : key === 'd01-sets' ? 'dia:synthetic-sets' : 'dia:synthetic-water';
    const id = `${diagram}/${node}`;
    const before = (await elements(page, key)).filter((e) => e.type === 'text');
    const c = await centre(page, key, id);
    await box(page, key).locator('.excalidraw').first().focus();
    await page.mouse.click(c.x, c.y);
    await page.keyboard.press('Enter');
    await page.keyboard.press('ControlOrMeta+a');
    await page.keyboard.press('Backspace');
    await page.keyboard.press('Escape');
    await page.mouse.click(c.x, c.y);
    await page.keyboard.press('Enter');
    await page.keyboard.type('SECOND LABEL');
    await page.keyboard.press('Escape');
    await page.waitForTimeout(400);
    const texts = await page.evaluate(([k, i]) => {
      const h = (window as unknown as { __diagram: Record<string, { elements: () => { type: string; containerId?: string | null; isDeleted?: boolean; originalText?: string }[] }> }).__diagram[k as string]!;
      return h.elements().filter((e) => e.type === 'text' && e.containerId === i && e.isDeleted !== true).map((e) => e.originalText ?? '');
    }, [key, id]);
    // The editor did act (the guard had to correct it), and the result is the one original label.
    expect(Number(await box(page, key).getAttribute('data-guard-updates'))).toBeGreaterThan(0);
    expect(texts).toHaveLength(1);
    expect(texts[0]).not.toContain('SECOND');
    expect((await elements(page, key)).filter((e) => e.type === 'text')).toHaveLength(before.length);
    await expect(page.locator(`[data-case-mount="${key}"]`).getByText('This diagram cannot be shown.')).toHaveCount(0);
    expect(cap.foreign).toEqual([]);
    expect(await cap.violations()).toEqual([]);
  });
}

const menu = (page: import('@playwright/test').Page) => page.locator('.context-menu');
const rightClick = async (page: import('@playwright/test').Page, at: { x: number; y: number }) => {
  // Close whatever the last step left open (the link editor, a menu) first.
  await page.locator('[data-case-mount] .excalidraw').first().focus();
  await page.keyboard.press('Escape');
  await page.keyboard.press('Escape');
  await page.mouse.click(at.x, at.y, { button: 'right' });
  await expect(menu(page)).toBeVisible();
};

test('Add link, Wrap selection in frame and Unlock all then deleting a node and a shown edge change nothing that counts', async ({ page }) => {
  const cap = await openCase(page, 'completion');
  const key = 'd01-water';
  await ready(page, [key]);
  const before = await elements(page, key);
  // The river box: on the right, where the properties panel never covers it.
  const river = await centre(page, key, 'dia:synthetic-water/river');
  await box(page, key).locator('.excalidraw').first().focus();

  // Add link from the context menu, a URL to another origin submitted.
  await page.mouse.click(river.x, river.y);
  await rightClick(page, river);
  await menu(page).getByText('Add link', { exact: true }).click();
  const input = page.locator('.excalidraw-hyperlinkContainer-input').first();
  await expect(input).toBeVisible();
  await input.fill('https://example.invalid/phish');
  await page.keyboard.press('Enter');
  await page.waitForTimeout(300);
  expect((await elements(page, key)).filter((e) => e.link !== null)).toEqual([]);

  // Wrap selection in frame.
  await page.mouse.click(river.x, river.y);
  await rightClick(page, river);
  await menu(page).getByText('Wrap selection in frame', { exact: true }).click();
  await page.waitForTimeout(300);
  expect((await elements(page, key)).filter((e) => e.type === 'frame')).toEqual([]);

  // Unlock all, then delete a given node and a shown edge.
  const rect = (await box(page, key).boundingBox())!;
  await rightClick(page, { x: rect.x + rect.width - 60, y: rect.y + rect.height - 100 });
  await menu(page).getByText('Unlock all', { exact: true }).click();
  await page.mouse.click(river.x, river.y);
  await page.keyboard.press('Delete');
  const e2 = await centre(page, key, 'dia:synthetic-water/e2');
  await page.mouse.click(e2.x, e2.y);
  await page.keyboard.press('Delete');
  await page.waitForTimeout(300);

  const after = await elements(page, key);
  expect(after.filter((e) => e.link !== null)).toEqual([]);
  expect(after.filter((e) => e.type === 'frame' || e.type === 'magicframe')).toEqual([]);
  for (const id of ['sea', 'cloud', 'rain', 'river', 'e1', 'e2', 'e4'].map((x) => `dia:synthetic-water/${x}`)) {
    const b = before.find((e) => e.id === id)!;
    const a = after.find((e) => e.id === id);
    expect(a, id).toBeDefined();
    expect([a?.x, a?.y, a?.locked], id).toEqual([b.x, b.y, b.locked]);
  }
  expect(await box(page, key).locator('a[href]').count()).toBe(0);
  expect(cap.foreign).toEqual([]);
  expect(await cap.violations()).toEqual([]);
});

// @trace FR-DIAGRAM-11
// Shortcuts by allow-list in the built page: open, save, export, link, help, the command palette and the hidden tools
// (frame, image, laser), each pressed with a node selected, change neither the active tool, the element count nor the
// open dialogs, and open no file chooser; the allowed keys still work: the tools, zoom, undo and redo of a drawn arrow
// and of a keyboard-added one.
import { expect, test } from '@playwright/test';
import { addByKeyboard, box, centre, drawArrow, elements, openCase, ready } from './lib';

const activeTool = (page: import('@playwright/test').Page) =>
  page.evaluate(() => (document.querySelector('[data-diagram-canvas] .App-toolbar input[type="radio"]:checked') as HTMLInputElement | null)?.getAttribute('data-testid') ?? null);
const dialogs = (page: import('@playwright/test').Page) => page.locator('.Modal, [role="dialog"].Dialog, .HelpDialog, .excalidraw-hyperlinkContainer, .command-palette-dialog').count();

test('blocked shortcuts do nothing; allowed ones work', async ({ page }) => {
  const cap = await openCase(page, 'draw');
  const key = 'd01-sets';
  await ready(page, [key]);
  const chooser: string[] = [];
  page.on('filechooser', () => chooser.push('opened'));
  const node = await centre(page, key, 'dia:synthetic-sets/graphs');
  await box(page, key).locator('.excalidraw').first().focus();
  await page.mouse.click(node.x, node.y);
  const tool = await activeTool(page);
  const count = (await elements(page, key)).length;
  const open = await dialogs(page);
  for (const combo of ['Control+o', 'Meta+o', 'Control+s', 'Meta+s', 'Control+Shift+e', 'Meta+Shift+e', 'Meta+k', 'Control+k', 'Control+/', 'Meta+/', 'Control+Shift+p', 'Meta+Shift+p', 'Shift+?', 'f', '9', 'k', 'Shift+L', 'Alt+a']) {
    await page.keyboard.press(combo);
    await page.waitForTimeout(50);
    expect(await activeTool(page), combo).toBe(tool);
    expect((await elements(page, key)).length, combo).toBe(count);
    expect(await dialogs(page), combo).toBe(open);
  }
  expect(chooser).toEqual([]);
  expect((await elements(page, key)).filter((e) => e.link !== null || e.type === 'frame')).toEqual([]);

  // Allowed: the arrow tool by `a` and `5`, the selection tool by `v` and `1`, undo after a keyboard-free change.
  await page.keyboard.press('a');
  expect(await activeTool(page)).toBe('toolbar-arrow');
  await page.keyboard.press('v');
  expect(await activeTool(page)).toBe('toolbar-selection');
  await page.keyboard.press('5');
  expect(await activeTool(page)).toBe('toolbar-arrow');
  await page.keyboard.press('1');
  expect(await activeTool(page)).toBe('toolbar-selection');
  const zoom = async () => (await box(page, key).locator('.reset-zoom-button').textContent())?.trim();
  const z0 = await zoom();
  await page.keyboard.press('ControlOrMeta+=');
  expect(await zoom()).not.toBe(z0);
  await page.keyboard.press('ControlOrMeta+0');
  expect(await zoom()).toBe('100%');
  // Undo and redo: an arrow drawn on the canvas and one added by the keyboard form.
  const arrows = async () => (await elements(page, key)).filter((e) => e.type === 'arrow').length;
  await drawArrow(page, key, 'dia:synthetic-sets/sets', 'dia:synthetic-sets/pairs');
  expect(await arrows()).toBe(1);
  await page.keyboard.press('ControlOrMeta+z');
  await expect.poll(arrows).toBe(0);
  await page.keyboard.press('ControlOrMeta+Shift+z');
  await expect.poll(arrows).toBe(1);
  await addByKeyboard(page, key, 'func', 'graphs');
  await expect.poll(arrows).toBe(2);
  await box(page, key).locator('.excalidraw').first().focus();
  await page.keyboard.press('ControlOrMeta+z');
  await expect.poll(arrows).toBe(1);
  expect(await cap.violations()).toEqual([]);
  expect(cap.foreign).toEqual([]);
});

// @trace FR-DIAGRAM-10
// Hidden UI in the built page, in English and Russian: no visible control reaches an egress feature (share, export,
// collaborate, library, AI, embed, image, help links) at load, after drawing, with either context menu open and with
// the properties panel open; no more-tools trigger and no font picker; both context menus non-empty, with Copy and
// Select all and without Paste, Add to library or Copy as SVG; a Tab walk focuses no hidden control; and the canvas
// chrome is within WEB-UI INV-UI-3 (no shadow blurred over 12 px, no backdrop filter, no non-blob background image),
// portal nodes included, in light and dark.
import { expect, test, type Page } from '@playwright/test';
import { box, centre, drawArrow, openCase, ready } from './lib';

const WORDS = {
  en: { copy: 'Copy', selectAll: 'Select all', paste: 'Paste', library: 'Add to library', svg: 'Copy to clipboard as SVG' },
  ru: { copy: 'Копировать', selectAll: 'Выбрать всё', paste: 'Вставить', library: 'Добавить в библиотеку', svg: 'Скопировать в буфер обмена как SVG' },
} as const;
const EGRESS = /share|export|collab|librar|библиотек|\bAI\b|text to diagram|mermaid|embed|web embed|image|изображ|help|справк|github|discord|twitter|youtube|excalidraw\.com|save to|open\b|открыть|сохранить|экспорт|поделиться/i;

/** Visible controls (and links) under the canvas container and the package's portals, with their names. */
const visibleControls = (page: Page) =>
  page.evaluate(() => {
    const roots = [...document.querySelectorAll('[data-diagram-canvas], body > .excalidraw, .excalidraw-modal-container')];
    const out: string[] = [];
    for (const root of roots)
      for (const el of root.querySelectorAll('a, button, [role="button"], [role="menuitem"], input, label, li')) {
        const r = (el as HTMLElement).getBoundingClientRect();
        const cs = getComputedStyle(el);
        if (r.width === 0 || r.height === 0 || cs.visibility === 'hidden' || cs.display === 'none') continue;
        const name = `${el.getAttribute('aria-label') ?? ''} ${el.getAttribute('title') ?? ''} ${(el.textContent ?? '').trim().slice(0, 60)}`.trim();
        if (el.tagName === 'A' && el.getAttribute('href')) out.push(`link ${el.getAttribute('href')}`);
        out.push(name);
      }
    return out;
  });

/** WEB-UI INV-UI-3's computed-style check over the canvas containers and the package's portal nodes. */
const chrome = (page: Page) =>
  page.evaluate(() => {
    const bad: string[] = [];
    const roots = [...document.querySelectorAll('[data-diagram-canvas], body > .excalidraw, .excalidraw-modal-container')];
    for (const root of roots)
      for (const el of [root, ...root.querySelectorAll('*')]) {
        const cs = getComputedStyle(el);
        if (cs.backgroundImage !== 'none' && !/^url\("?blob:/.test(cs.backgroundImage)) bad.push(`${el.className} background-image ${cs.backgroundImage.slice(0, 60)}`);
        const bf = (cs as unknown as { backdropFilter?: string }).backdropFilter;
        if (bf && bf !== 'none') bad.push(`${el.className} backdrop-filter ${bf}`);
        for (const layer of cs.boxShadow === 'none' ? [] : cs.boxShadow.split(/,(?![^(]*\))/)) {
          const lengths = layer.replace(/rgba?\([^)]*\)/g, '').match(/-?\d+(\.\d+)?px/g) ?? [];
          if (Number.parseFloat(lengths[2] ?? '0') > 12) bad.push(`${String(el.className).slice(0, 40)} box-shadow ${layer.trim()}`);
        }
      }
    return bad;
  });

const scan = async (page: Page, state: string) => {
  const controls = await visibleControls(page);
  expect(controls.filter((c) => c.startsWith('link ')), state).toEqual([]);
  expect(controls.filter((c) => EGRESS.test(c)), state).toEqual([]);
  expect(await chrome(page), state).toEqual([]);
};

for (const lang of ['en', 'ru'] as const) {
  for (const scheme of ['light', 'dark'] as const) {
    test(`${lang} ${scheme}: no egress control and Calm chrome in every state; both menus as specified`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: scheme });
      await openCase(page, 'all', { ui: lang });
      await ready(page, ['d01-cache', 'd01-water', 'd01-sets', 'graph']);
      await scan(page, 'load');
      await expect(page.locator('.App-toolbar__extra-tools-trigger:visible')).toHaveCount(0);
      await expect(page.locator('.FontPicker__container:visible')).toHaveCount(0);
      await expect(page.locator('[data-diagram-canvas] [data-testid="toolbar-freedraw"]:visible')).toHaveCount(0);

      const key = 'd01-sets';
      await drawArrow(page, key, 'dia:synthetic-sets/sets', 'dia:synthetic-sets/pairs');
      await scan(page, 'after drawing (the properties panel open on the new arrow)');

      // The selection context menu.
      const node = await centre(page, key, 'dia:synthetic-sets/rel');
      await page.mouse.click(node.x, node.y);
      await scan(page, 'properties panel of a node');
      await page.mouse.click(node.x, node.y, { button: 'right' });
      const menu = page.locator('.context-menu');
      await expect(menu).toBeVisible();
      const w = WORDS[lang];
      await expect(menu.getByText(w.copy, { exact: true })).toBeVisible();
      await expect(menu.getByText(w.paste, { exact: true })).toBeHidden();
      await expect(menu.getByText(w.library, { exact: true })).toHaveCount(0);
      await expect(menu.getByText(w.svg, { exact: true })).toHaveCount(0);
      await scan(page, 'selection context menu');
      await page.keyboard.press('Escape');

      // The canvas context menu.
      const rect = (await box(page, key).boundingBox())!;
      await page.mouse.click(rect.x + rect.width - 60, rect.y + rect.height - 100);
      await page.mouse.click(rect.x + rect.width - 60, rect.y + rect.height - 100, { button: 'right' });
      await expect(menu).toBeVisible();
      await expect(menu.getByText(w.selectAll, { exact: true })).toBeVisible();
      await expect(menu.getByText(w.paste, { exact: true })).toBeHidden();
      await scan(page, 'canvas context menu');
      await page.keyboard.press('Escape');
    });
  }
}

test('completion shows neither a blanked label nor a blanked edge before Check (code review round 1)', async ({ page }) => {
  await openCase(page, 'completion');
  await ready(page, ['d01-water']);
  const m = page.locator('[data-case-mount="d01-water"]');
  await expect(m.getByLabel('Missing label next to Облако')).toBeVisible();
  const text = await m.evaluate((el) => {
    const opts = [...el.querySelectorAll('option')].map((o) => o.textContent);
    const labels = [...el.querySelectorAll('label, pre, legend, p, li')].map((x) => x.textContent);
    return [...opts, ...labels].join('\n');
  });
  expect(text).not.toContain('Осадки');
  expect(text).not.toMatch(/Осадки|→ переходит в → Река/);
});

test('a Tab walk through a canvas focuses no hidden control', async ({ page }) => {
  await openCase(page, 'draw');
  await ready(page, ['d01-sets']);
  await page.getByTestId('outside').focus();
  const seen: string[] = [];
  for (let i = 0; i < 40; i += 1) {
    await page.keyboard.press('Tab');
    const f = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      if (el === null) return null;
      const r = el.getBoundingClientRect();
      const hidden = r.width === 0 || r.height === 0 || getComputedStyle(el).visibility === 'hidden' || el.closest('[inert]') !== null;
      return { name: `${el.tagName} ${el.getAttribute('aria-label') ?? el.getAttribute('data-testid') ?? el.className}`, hidden };
    });
    if (f === null) break;
    if (f.hidden) seen.push(f.name);
  }
  expect(seen).toEqual([]);
});

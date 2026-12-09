// @trace FR-DIAGRAM-5
// Labels measured after the fonts load: a 60-character Cyrillic label and a long English one stay inside their boxes;
// a 12-node diagram opens scrolled to content and zoomed to fit its container.
import { expect, test } from '@playwright/test';
import { box, centre, openCase, ready } from './lib';

type El = { id: string; type: string; x: number; y: number; width: number; height: number; containerId?: string | null; isDeleted?: boolean };
const scene = (page: import('@playwright/test').Page, key: string) =>
  page.evaluate((k) => (window as unknown as { __diagram: Record<string, { elements: () => El[] }> }).__diagram[k]!.elements().filter((e) => e.isDeleted !== true).map((e) => ({ id: e.id, type: e.type, x: e.x, y: e.y, width: e.width, height: e.height, containerId: e.containerId ?? null })), key);

const inside = (els: El[]) => {
  const out: string[] = [];
  for (const t of els.filter((e) => e.type === 'text' && e.containerId !== null)) {
    const c = els.find((e) => e.id === t.containerId);
    if (c === undefined || c.type === 'arrow') continue;
    const ok = t.x >= c.x - 0.5 && t.y >= c.y - 0.5 && t.x + t.width <= c.x + c.width + 0.5 && t.y + t.height <= c.y + c.height + 0.5;
    if (!ok) out.push(`${c.id}: text ${t.x},${t.y},${t.width}x${t.height} box ${c.x},${c.y},${c.width}x${c.height}`);
  }
  return out;
};

test('a 60-character Cyrillic label and long English labels stay inside their boxes after the fonts load', async ({ page }) => {
  await openCase(page, 'max');
  await ready(page, ['spec-max-ru']);
  expect(inside(await scene(page, 'spec-max-ru'))).toEqual([]);
  await openCase(page, 'labels-en');
  await ready(page, ['spec-draw-en']);
  expect(inside(await scene(page, 'spec-draw-en'))).toEqual([]);
});

test('a 12-node diagram fits its container', async ({ page }) => {
  await openCase(page, 'max');
  await ready(page, ['spec-max-ru']);
  const b = box(page, 'spec-max-ru');
  await b.scrollIntoViewIfNeeded();
  const rect = (await b.boundingBox())!;
  const nodes = (await scene(page, 'spec-max-ru')).filter((e) => e.type === 'rectangle');
  expect(nodes).toHaveLength(12);
  for (const n of nodes) {
    const c = await centre(page, 'spec-max-ru', n.id);
    expect(c.x > rect.x && c.x < rect.x + rect.width && c.y > rect.y && c.y < rect.y + rect.height, n.id).toBe(true);
  }
});

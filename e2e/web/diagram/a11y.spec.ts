// @trace FR-DIAGRAM-16
// Accessibility in the built page: axe finds no serious or critical violation on each view in light and dark; the
// canvas container's accessible name; the collapsed "Diagram as text" disclosure; a graph item answered by keyboard
// alone; nothing animates under prefers-reduced-motion.
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { openCase, ready } from './lib';

for (const scheme of ['light', 'dark'] as const) {
  for (const [name, keys] of [['worked', ['d01-cache']], ['completion', ['d01-water']], ['draw', ['d01-sets']], ['graph', ['graph']]] as const) {
    test(`axe: ${name} in ${scheme}`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: scheme });
      await openCase(page, name);
      await ready(page, [...keys]);
      const results = await new AxeBuilder({ page }).include('main').analyze();
      const serious = results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical');
      expect(serious.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`)).toEqual([]);
    });
  }
}

test('the accessible name and the collapsed text equivalent', async ({ page }) => {
  await openCase(page, 'worked');
  await ready(page, ['d01-cache']);
  await expect(page.getByRole('group', { name: 'Diagram: Request, Cache lookup, Hit, …' })).toBeVisible();
  const details = page.locator('[data-case-mount="d01-cache"] details.diagram-text');
  await expect(details).not.toHaveAttribute('open', '');
  await details.locator('summary').click();
  await expect(details.locator('pre')).toContainText('Request → flows to → Cache lookup');
});

test('a graph item answered by keyboard alone', async ({ page }) => {
  await openCase(page, 'graph');
  await ready(page, ['graph']);
  const m = page.locator('[data-case-mount="graph"]');
  const pick = async (from: string, to: string) => {
    await m.getByLabel('From', { exact: true }).focus();
    await m.getByLabel('From', { exact: true }).selectOption(from);
    await page.keyboard.press('Tab');
    await m.getByLabel('To', { exact: true }).selectOption(to);
    await page.keyboard.press('Tab');
    await expect(m.getByRole('button', { name: 'Add arrow' })).toBeFocused();
    await page.keyboard.press('Enter');
  };
  await pick('sun', 'heat');
  await pick('heat', 'vapour');
  await pick('heat', 'wind');
  await m.getByRole('button', { name: 'Submit' }).focus();
  await page.keyboard.press('Enter');
  await expect(m.getByText('Correct.')).toBeVisible();
});

test('nothing animates under prefers-reduced-motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await openCase(page, 'all');
  await ready(page, ['d01-cache', 'd01-water', 'd01-sets', 'graph']);
  const running = await page.evaluate(() => document.getAnimations().filter((a) => a.playState === 'running').map((a) => (a.effect as KeyframeEffect | null)?.target?.className ?? 'unknown'));
  expect(running).toEqual([]);
});

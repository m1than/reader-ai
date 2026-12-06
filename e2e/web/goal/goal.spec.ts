// @trace FR-GOAL-30 FR-GOAL-26 FR-GOAL-27 FR-GOAL-29 FR-UI-35
// [browser] SRV-GOAL's web revision in the built SPA behind WEB-UI's test server (production CSP): the goal page (a
// goal with the re-ask card, the editor, the delete dialog, the JSON export) and the intake panel on /import (Q1, Q2
// with chips, Q6, Q8) at 1280, 1024 and 390 px in light and dark: axe with no serious or critical issue, no
// horizontal overflow, a visible focus outline on Tab, and no securitypolicyviolation. The goal routes answer from
// VEC-GOAL-9 (web/test-server/server.mjs, `POST /__test__/reset` forgets the intake).
// Run on request: `cd web && npm run build && npm run build-storybook && npm run e2e -- goal`.
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const WIDTHS = [1280, 1024, 390] as const;
const SCHEMES = ['light', 'dark'] as const;
const FX = JSON.parse(readFileSync(join(__dirname, '../../../spec/fixtures/SRV-GOAL/web-bodies.json'), 'utf8')) as {
  page: { with_goal: { current: unknown; versions: unknown } };
  views: Record<string, { text?: string }>;
};

const settle = (page: Page) =>
  page.waitForFunction(() => document.getAnimations().every((a) => a.playState !== 'running'), null, { timeout: 2000 }).catch(() => undefined);
const check = async (page: Page, what: string) => {
  await settle(page);
  const result = await new AxeBuilder({ page }).analyze();
  const serious = result.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical');
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`), what).toEqual([]);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, `${what}: horizontal overflow`).toBeLessThanOrEqual(0);
  expect(await page.evaluate(() => (window as unknown as { __csp: string[] }).__csp), `${what}: CSP`).toEqual([]);
};
/** Tabs through the page's controls inside main#content (FR-GOAL-30: each reached control shows a 2px outline). */
const focusVisible = async (page: Page, what: string) => {
  let seen = 0;
  for (let i = 0; i < 60; i += 1) {
    await page.keyboard.press('Tab');
    const state = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      if (!el || el === document.body) return { done: true };
      if (!el.closest('main#content')) return { skip: true };
      const s = getComputedStyle(el);
      return { tag: `${el.tagName} ${el.textContent?.slice(0, 30) ?? ''}`, style: s.outlineStyle, width: parseFloat(s.outlineWidth) };
    });
    if ('done' in state) break;
    if ('skip' in state) continue;
    seen += 1;
    expect(state.style, `${what}: outline style on ${state.tag}`).not.toBe('none');
    expect(state.width, `${what}: outline width on ${state.tag}`).toBeGreaterThanOrEqual(2);
  }
  expect(seen, `${what}: controls reached`).toBeGreaterThan(3);
};
const prepare = async (page: Page, width: number, scheme: 'light' | 'dark') => {
  await page.request.post('/__test__/reset');
  await page.setViewportSize({ width, height: 900 });
  await page.emulateMedia({ colorScheme: scheme });
  await page.addInitScript(() => {
    (window as unknown as { __csp: string[] }).__csp = [];
    document.addEventListener('securitypolicyviolation', (e) => (window as unknown as { __csp: string[] }).__csp.push(`${e.violatedDirective} ${e.blockedURI}`));
  });
};

test.afterEach(async ({ page }) => {
  await page.request.post('/__test__/reset');
});

for (const scheme of SCHEMES) {
  for (const width of WIDTHS) {
    test(`the goal page at ${width} px, ${scheme}: goal, re-ask, editor, delete dialog, export`, async ({ page }) => {
      await prepare(page, width, scheme);
      await page.goto('/courses/c-fixture/goal');
      await expect(page.getByRole('heading', { level: 1, name: 'Your goal' })).toBeVisible();
      await expect(page.getByText(/^Is your goal still this:/)).toBeVisible();
      await expect(page.getByRole('switch', { name: 'Send my goal to the tutor' })).toBeVisible();
      await check(page, `goal page ${width} ${scheme}`);
      await focusVisible(page, `goal page ${width} ${scheme}`);

      const download = page.waitForEvent('download');
      await page.getByRole('button', { name: 'Download (JSON)' }).click();
      const file = await download;
      expect(file.suggestedFilename()).toBe('goal-c-fixture.json');
      const saved = JSON.parse(readFileSync(await file.path(), 'utf8')) as Record<string, unknown>;
      expect(saved).toEqual({ course_id: 'c-fixture', current: FX.page.with_goal.current, versions: FX.page.with_goal.versions });

      await page.getByRole('button', { name: 'Edit' }).click();
      await expect(page.getByRole('textbox', { name: 'Your goal in one or two sentences' })).toBeVisible();
      await check(page, `editor ${width} ${scheme}`);
      await page.getByRole('button', { name: 'Cancel' }).click();

      await page.getByRole('button', { name: 'Delete…' }).click();
      const dialog = page.getByRole('dialog', { name: 'Delete your goal for this course?' });
      await expect(dialog).toBeVisible();
      await dialog.getByRole('textbox', { name: 'Type ivan to confirm' }).fill('ivan');
      await check(page, `delete dialog ${width} ${scheme}`);
      await dialog.getByRole('button', { name: 'Cancel' }).click();
    });

    test(`the intake panel on /import at ${width} px, ${scheme}: Q1, Q2 with chips, Q6, Q8`, async ({ page }) => {
      await prepare(page, width, scheme);
      await page.goto('/import');
      await page.locator('input[type="file"]').setInputFiles({ name: 'Synthetic chapter 1.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.7\n' + 'x'.repeat(64)) });
      await page.getByRole('button', { name: 'Upload', exact: true }).click();
      const panel = page.locator('section#goal');
      await expect(panel.getByRole('button', { name: 'Set your goal' })).toBeVisible();
      await panel.getByRole('button', { name: 'Set your goal' }).click();
      const q1 = panel.getByRole('textbox', { name: FX.views.start!.text! });
      await expect(q1).toBeVisible();
      await expect(panel.getByRole('checkbox', { name: 'Let the model ask follow-up questions' })).not.toBeChecked();
      await check(page, `Q1 ${width} ${scheme}`);
      await q1.fill('Run the synthetic service calmly');
      await panel.getByRole('button', { name: 'Answer' }).click();
      await panel.getByRole('textbox', { name: FX.views.q1_probe_script!.text! }).fill('Quiet nights');
      await panel.getByRole('button', { name: 'Answer' }).click();
      await expect(panel.getByRole('radiogroup', { name: 'What kind of goal is it?' })).toBeVisible();
      await check(page, `Q2 ${width} ${scheme}`);
      await panel.getByRole('radio', { name: 'Apply it at work' }).check();
      await panel.getByRole('textbox').fill('Weekly on-call');
      await panel.getByRole('button', { name: 'Answer' }).click();
      await panel.getByRole('button', { name: 'Skip' }).click();
      await panel.getByRole('button', { name: 'Continue', exact: true }).click();
      await expect(panel.getByText(FX.views.q6_ask!.text!)).toBeVisible();
      await check(page, `Q6 ${width} ${scheme}`);
      await panel.getByRole('checkbox', { name: /^Focus/ }).first().check();
      await panel.getByRole('button', { name: 'Save the choice' }).click();
      await expect(panel.getByRole('textbox', { name: 'Your goal in one or two sentences' })).toBeVisible();
      await check(page, `Q8 ${width} ${scheme}`);
      await focusVisible(page, `Q8 ${width} ${scheme}`);
    });
  }
}

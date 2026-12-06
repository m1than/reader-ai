// @trace FR-UI-36
// [browser] Run on request: `cd web && npm run build && npm run build-storybook && npm run e2e`.
// Storybook at /storybook/ under its own CSP, read by the test server from deploy/Caddyfile's `header @storybook`
// line (OPS-DEPLOY FR-DEPLOY-7): the build's inline scripts are exactly the policy's hashes; the manager, five
// sidebar stories and every story's preview page render with no CSP violation in any frame and without one request
// to the api (/api/, /mcp) or one WebSocket, since Storybook shares the app's origin and its session cookie.
import { expect, test, type Page } from '@playwright/test';
import { spawnSync } from 'node:child_process';
import { join } from 'node:path';

// Every frame reports into the top page through one exposed function; pages and frames add the listener at start.
const collectViolations = async (page: Page): Promise<string[]> => {
  const seen: string[] = [];
  await page.exposeFunction('__cspViolation', (v: string) => seen.push(v));
  await page.addInitScript(() => {
    document.addEventListener('securitypolicyviolation', (e) => {
      (window as unknown as { __cspViolation: (v: string) => void }).__cspViolation(
        `${location.pathname} ${e.violatedDirective} ${e.blockedURI}`,
      );
    });
  });
  return seen;
};

test('the Storybook CSP allows exactly the build’s inline scripts', () => {
  // The same check `npm run build-storybook` runs (web/scripts/storybook-csp.mjs), on the build this run serves.
  const run = spawnSync(process.execPath, [join(__dirname, '../../../web/scripts/storybook-csp.mjs')], { encoding: 'utf8' });
  expect(run.status, run.stderr).toBe(0);
  expect(run.stdout).toMatch(/^Storybook CSP: [1-9]\d* inline script hashes match the build$/m);
});

test('the manager and its stories render under the Storybook CSP with no violation and no api call', async ({ page, request }) => {
  test.setTimeout(5 * 60_000);
  const violations = await collectViolations(page);
  const apiCalls: string[] = [];
  page.on('request', (r) => {
    const path = new URL(r.url()).pathname;
    if (path.startsWith('/api/') || path === '/mcp' || path.startsWith('/mcp/')) apiCalls.push(`${r.method()} ${path}`);
  });
  page.on('websocket', (ws) => apiCalls.push(`WS ${new URL(ws.url()).pathname}`));
  const head = await request.get('/storybook/');
  expect(head.headers()['content-security-policy']).toContain("frame-ancestors 'self'");
  expect((await request.get('/')).headers()['content-security-policy']).toContain("frame-ancestors 'none'");

  await page.goto('/storybook/');
  const preview = page.frameLocator('#storybook-preview-iframe');
  await expect(preview.locator('#storybook-root > *').first()).toBeVisible({ timeout: 20_000 });
  const links = page.locator('#storybook-explorer-tree a');
  expect(await links.count()).toBeGreaterThanOrEqual(5);
  for (let i = 0; i < 5; i += 1) {
    await links.nth(i).click();
    await expect(preview.locator('#storybook-root > *').first()).toBeVisible({ timeout: 10_000 });
  }

  const index = (await (await request.get('/storybook/index.json')).json()) as { entries: Record<string, { type: string; id: string }> };
  const stories = Object.values(index.entries).filter((e) => e.type === 'story');
  expect(stories.length).toBeGreaterThan(0);
  for (const story of stories) {
    await page.goto(`/storybook/iframe.html?id=${story.id}&viewMode=story`);
    await page.waitForSelector('#storybook-root > *', { timeout: 10_000 });
    // Play functions run after the first render; let each story settle before the next navigation.
    await page.waitForLoadState('networkidle');
  }
  await page.waitForTimeout(500); // a late report from the last story still lands before the assertion
  expect(violations).toEqual([]);
  expect(apiCalls).toEqual([]);
});

// @trace FR-UI-36
// [browser] Run on request: `cd web && npm run build && npm run build-storybook && npm run e2e`.
// Storybook at /storybook/ under its own CSP, read by the test server from deploy/Caddyfile's `header @storybook`
// line (OPS-DEPLOY FR-DEPLOY-7): the build's inline scripts are exactly the policy's hashes, and the manager, five
// sidebar stories and every story's preview page render with no CSP violation in any frame.
import { expect, test, type Page } from '@playwright/test';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const REPO = join(__dirname, '../../..');
const CADDYFILE = readFileSync(join(REPO, 'deploy/Caddyfile'), 'utf8');
const BUILD = join(REPO, 'web/storybook-static');

const storybookCsp = (): Map<string, string[]> => {
  const m = /^\theader @storybook Content-Security-Policy "([^"]+)"$/m.exec(CADDYFILE);
  if (!m) throw new Error('no Storybook CSP in deploy/Caddyfile');
  return new Map(m[1]!.split(';').map((d) => d.trim().split(/\s+/)).map(([name, ...sources]) => [name!, sources]));
};

const inlineScriptHashes = (): Set<string> => {
  const out = new Set<string>();
  for (const page of ['index.html', 'iframe.html']) {
    const html = readFileSync(join(BUILD, page), 'utf8');
    for (const m of html.matchAll(/<script(\s[^>]*)?>([\s\S]*?)<\/script>/g)) {
      if (/\ssrc=/.test(m[1] ?? '')) continue;
      out.add(`'sha256-${createHash('sha256').update(m[2]!, 'utf8').digest('base64')}'`);
    }
  }
  return out;
};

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
  const policy = storybookCsp().get('script-src') ?? [];
  expect(policy[0]).toBe("'self'");
  const built = [...inlineScriptHashes()].sort();
  expect(built.length).toBeGreaterThan(0);
  expect(policy.slice(1).sort(), `deploy/Caddyfile's Storybook script-src must list: ${built.join(' ')}`).toEqual(built);
});

test('the manager and its stories render under the Storybook CSP with no violation', async ({ page, request }) => {
  test.setTimeout(5 * 60_000);
  const violations = await collectViolations(page);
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
  }
  expect(violations).toEqual([]);
});

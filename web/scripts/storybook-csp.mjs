#!/usr/bin/env node
// WEB-UI FR-UI-36 / OPS-DEPLOY FR-DEPLOY-7: the Storybook CSP in deploy/Caddyfile allows scripts only by hash, so the
// hash set must equal the inline scripts of the build. `npm run build-storybook` runs this after `storybook build`
// (so tools/ci-local.sh's Storybook step fails on drift), and e2e/web/ui/storybook.spec.ts spawns this script. Not run
// in caddy.Dockerfile: the image copies neither deploy/Caddyfile nor web/scripts (FR-DEPLOY-2's allow-list), and the
// opt-in [image: build] test compares the image's pages with the Caddyfile instead.
//   node scripts/storybook-csp.mjs        exit 1 and print the hashes the Caddyfile must list when they differ
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const web = resolve(fileURLToPath(new URL('..', import.meta.url)));
const repo = resolve(web, '..');

/** The `script-src` sources of the Caddyfile's `header @storybook Content-Security-Policy "…"` line. */
export const caddyStorybookScriptSrc = (caddyfile = readFileSync(join(repo, 'deploy/Caddyfile'), 'utf8')) => {
  const m = /^\theader @storybook Content-Security-Policy "([^"]+)"$/m.exec(caddyfile);
  if (!m) throw new Error('no Storybook CSP (`header @storybook`) in deploy/Caddyfile');
  const directive = m[1].split(';').map((d) => d.trim().split(/\s+/)).find(([name]) => name === 'script-src');
  if (!directive) throw new Error('the Storybook CSP has no script-src');
  return directive.slice(1);
};

/** CSP hash sources of every inline <script> (no src attribute) of the build's index.html and iframe.html. */
export const builtInlineScriptHashes = (build = join(web, 'storybook-static')) => {
  const out = new Set();
  for (const page of ['index.html', 'iframe.html']) {
    const html = readFileSync(join(build, page), 'utf8');
    for (const m of html.matchAll(/<script(\s[^>]*)?>([\s\S]*?)<\/script>/g)) {
      if (/\ssrc=/.test(m[1] ?? '')) continue;
      out.add(`'sha256-${createHash('sha256').update(m[2], 'utf8').digest('base64')}'`);
    }
  }
  return [...out].sort();
};

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [self, ...hashes] = caddyStorybookScriptSrc();
  const built = builtInlineScriptHashes();
  if (self !== "'self'" || JSON.stringify([...hashes].sort()) !== JSON.stringify(built)) {
    console.error(
      "deploy/Caddyfile's Storybook script-src must be exactly: 'self' " + built.join(' ') +
        '\n(it has: ' + [self, ...hashes].join(' ') + ')',
    );
    process.exit(1);
  }
  console.log(`Storybook CSP: ${built.length} inline script hashes match the build`);
}

// @vitest-environment node
// @trace FR-DIAGRAM-1 FR-DIAGRAM-2 FR-DIAGRAM-4 NFR-DIAGRAM-1
// Real vite builds with the plugin: the harness root builds with the manifest equal to ROWS, PINNED and FONTS, the
// fonts emitted exactly, no Excalidraw code in an initial chunk, the lazy canvas chunk within NFR-DIAGRAM-1, no esm.sh
// and no package CSS data: URL at any depth, the distinct data: literals of its JS pinned; a second build with the same
// plugin instance (a watch rebuild) succeeds with an unchanged manifest; one-import fixture roots reject with the
// code of each tamper; a root that never imports the package writes the `used: false` manifest.
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { join, relative } from 'node:path';
import { gzipSync } from 'node:zlib';
import react from '@vitejs/plugin-react';
import { type InlineConfig, build } from 'vite';
import { afterAll, describe, expect, it } from 'vitest';
import { FONTS, FONT_OUT, MANIFEST, type Manifest, PINNED, ROWS, type Row, excalidrawPatch, packageRoot } from './excalidraw-patch';

// Vite picks the package's `development` or `production` export by NODE_ENV, which Vitest sets to `test`: the builds
// here are production builds, as `vite build` is (with `test`, the plugin rightly refuses dist/dev/).
process.env.NODE_ENV = 'production';

const web = join(import.meta.dirname, '..');
const harness = join(import.meta.dirname, 'harness');
const pkgRoot = packageRoot(web);
// Fixture roots live under web/node_modules so the package resolves from them; removed after the run.
const scratch = mkdtempSync(join(web, 'node_modules', '.patch-build-'));
afterAll(() => rmSync(scratch, { recursive: true, force: true }));

const walk = (dir: string): string[] =>
  readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });

const run = async (root: string, outDir: string, plugin = excalidrawPatch(), extra: InlineConfig = {}) => {
  await build({
    configFile: false,
    logLevel: 'silent',
    root,
    base: extra.base ?? '/',
    plugins: [react(), plugin],
    ...(extra.resolve ? { resolve: extra.resolve } : {}),
    build: { outDir, emptyOutDir: true, assetsInlineLimit: 0, manifest: true },
  });
  return JSON.parse(readFileSync(join(outDir, MANIFEST), 'utf8')) as Manifest;
};

const fixture = (name: string, files: Record<string, string>) => {
  const root = join(scratch, name);
  for (const [rel, text] of Object.entries(files)) {
    mkdirSync(join(root, rel, '..'), { recursive: true });
    writeFileSync(join(root, rel), text);
  }
  if (!('index.html' in files)) writeFileSync(join(root, 'index.html'), '<!doctype html><script type="module" src="./main.js"></script>');
  return root;
};
const oneImport = () => fixture(`one-${Math.random().toString(36).slice(2)}`, {
  'main.js': "import { Excalidraw } from '@excalidraw/excalidraw';\nimport '@excalidraw/excalidraw/index.css';\nconsole.log(Excalidraw);\n",
});

describe('the harness build (FR-DIAGRAM-1, -2, -4, NFR-DIAGRAM-1)', () => {
  const out = join(scratch, 'harness-dist');
  let manifest: Manifest;
  const plugin = excalidrawPatch();

  it('builds with the manifest equal to ROWS, PINNED and FONTS', async () => {
    manifest = await run(harness, out, plugin, { base: '/__diagram__/' });
    expect(manifest.used).toBe(true);
    expect(manifest.version).toBe(PINNED.version);
    expect(manifest.files).toEqual(PINNED.files);
    expect(manifest.rows.map((r) => `${r.file}|${r.id}|${r.matches.join(',')}`).sort()).toEqual(
      ROWS.map((r) => `${r.file}|${r.id}|${r.edits.map((e) => e.count).join(',')}`).sort(),
    );
    expect(manifest.fonts.sort()).toEqual(FONTS.map((f) => `${FONT_OUT}/${f}`).sort());
    expect(manifest.assets).toHaveLength(7);
  }, 180_000);

  it('emits exactly FONTS under assets/excalidraw/fonts/', () => {
    const fonts = walk(join(out, 'assets/excalidraw/fonts')).map((f) => relative(out, f)).sort();
    expect(fonts).toEqual(FONTS.map((f) => `${FONT_OUT}/${f}`).sort());
    for (const f of FONTS) expect(readFileSync(join(out, FONT_OUT, f))).toEqual(readFileSync(join(pkgRoot, 'dist/prod/fonts/Excalifont', f)));
  });

  it('keeps Excalidraw out of every initial chunk and in the lazy canvas chunk, within NFR-DIAGRAM-1', () => {
    const vm = JSON.parse(readFileSync(join(out, '.vite/manifest.json'), 'utf8')) as Record<string, { file: string; isEntry?: boolean; isDynamicEntry?: boolean; imports?: string[]; src?: string }>;
    const initial = new Set<string>();
    const visit = (key: string) => {
      if (initial.has(key)) return;
      initial.add(key);
      for (const i of vm[key]?.imports ?? []) visit(i);
    };
    for (const [k, v] of Object.entries(vm)) if (v.isEntry) visit(k);
    const marker = 'ASSETS_FALLBACK_URL';
    for (const k of initial) expect(readFileSync(join(out, vm[k]!.file), 'utf8').includes(marker), k).toBe(false);
    const canvasKey = Object.keys(vm).find((k) => k.endsWith('src/diagram/Canvas.tsx'));
    expect(canvasKey).toBeDefined();
    const eager = new Set<string>();
    const pull = (key: string) => {
      if (eager.has(key) || initial.has(key)) return;
      eager.add(key);
      for (const i of vm[key]?.imports ?? []) pull(i);
    };
    pull(canvasKey!);
    const texts = [...eager].map((k) => readFileSync(join(out, vm[k]!.file)));
    expect(texts.some((t) => t.toString('utf8').includes(marker))).toBe(true);
    const gzip = texts.reduce((n, t) => n + gzipSync(t, { level: 9 }).length, 0);
    console.log(`NFR-DIAGRAM-1: lazy canvas chunk and its eager imports, gzip -9: ${gzip} B (${eager.size} chunk(s))`);
    // NFR-DIAGRAM-1: measured 339,388 B at Green (2026-12-06); threshold measured + 10 %.
    expect(gzip).toBeLessThanOrEqual(373327);
  });

  it('leaves no esm.sh anywhere and no package CSS data: URL, and pins the distinct data: literals of its JS', () => {
    const files = walk(out).filter((f) => /\.(js|css)$/.test(f));
    for (const f of files) expect(readFileSync(f, 'utf8').includes('esm.sh'), f).toBe(false);
    for (const f of files.filter((x) => x.endsWith('.css'))) {
      const css = readFileSync(f, 'utf8');
      for (const m of css.matchAll(/([^{}]+)\{([^{}]*)\}/g))
        if (/excalidraw/i.test(m[1] ?? '')) expect(/url\(\s*["']?\s*data:/i.test(m[2] ?? ''), `${f} ${m[1]}`).toBe(false);
    }
    const literals = new Set<string>();
    for (const f of files.filter((x) => x.endsWith('.js')))
      for (const m of readFileSync(f, 'utf8').matchAll(/data:[a-z]+\/[a-z0-9.+-]+[;,]/gi)) literals.add(m[0].toLowerCase());
    console.log(`distinct data: literals in the harness JS: ${[...literals].sort().join(' ')}`);
    expect([...literals].sort()).toEqual(DATA_LITERALS);
  });

  it('builds again with the same plugin instance (a watch rebuild) with an unchanged manifest', async () => {
    const again = await run(harness, out, plugin, { base: '/__diagram__/' });
    expect(again).toEqual(manifest);
  }, 180_000);
});

// Measured at Green (2026-12-06, the harness build): the distinct data: literal prefixes in its JS, all in code paths
// the views never take (export, font inlining, the subsetting worker, image paste) or blocked by the CSP if they did;
// FR-DIAGRAM-14's browser run sees no violation. A new prefix fails here until it is reviewed.
const DATA_LITERALS: string[] = [
  'data:application/octet-stream;', 'data:font/woff2;', 'data:image/jpeg;', 'data:image/svg+xml;', 'data:text/html;',
  'data:text/javascript;',
];

describe('tampered builds reject naming the code (FR-DIAGRAM-2)', () => {
  it('patch_sha256 through options.read', async () => {
    const root = oneImport();
    const read = (p: string) => {
      const b = readFileSync(p);
      return p.endsWith(join('dist', 'prod', 'index.js')) ? Buffer.concat([b, Buffer.from('\n')]) : b;
    };
    await expect(run(root, join(root, 'dist'), excalidrawPatch({ read }))).rejects.toThrow(/patch_sha256/);
  }, 120_000);

  it('patch_anchor through options.rows', async () => {
    const root = oneImport();
    const rows: Row[] = ROWS.map((r) => (r.id === 'context-menu-library' ? { ...r, edits: [{ ...r.edits[0]!, find: '$p,$e,jp,$e,up,gpX' }] } : r));
    await expect(run(root, join(root, 'dist'), excalidrawPatch({ rows }))).rejects.toThrow(/patch_anchor/);
  }, 120_000);

  it("patch_module_outside with resolve.conditions ['development']", async () => {
    const root = oneImport();
    await expect(run(root, join(root, 'dist'), excalidrawPatch(), { resolve: { conditions: ['development'] } })).rejects.toThrow(/patch_module_outside/);
  }, 120_000);

  it('patch_module_outside for a second-root copy only', async () => {
    const root = fixture('second-root', {
      'node_modules/@excalidraw/excalidraw/dist/prod/x.js': 'export const x = 1;\n',
      'main.js': "import { x } from './node_modules/@excalidraw/excalidraw/dist/prod/x.js';\nconsole.log(x);\n",
    });
    await expect(run(root, join(root, 'dist'))).rejects.toThrow(/patch_module_outside/);
  }, 120_000);

  it('patch_output for a copy with no marker in its path that holds EXCALIDRAW_ASSET_PATH', async () => {
    const root = fixture('alias-copy', {
      'vendor/copy.js': 'export const p = () => window.EXCALIDRAW_ASSET_PATH;\n',
      'main.js': "import { p } from './vendor/copy.js';\nconsole.log(p());\n",
    });
    await expect(run(root, join(root, 'dist'))).rejects.toThrow(/patch_output/);
  }, 120_000);

  it('rewrites and scans the one stylesheet of a build with cssCodeSplit: false (the output hooks run after Vite\'s CSS)', async () => {
    const root = oneImport();
    const out = join(root, 'dist');
    await build({
      configFile: false, logLevel: 'silent', root, plugins: [excalidrawPatch()],
      build: { outDir: out, emptyOutDir: true, assetsInlineLimit: 0, cssCodeSplit: false },
    });
    const css = walk(out).filter((f) => f.endsWith('.css'));
    expect(css.length).toBeGreaterThan(0);
    for (const f of css) {
      const text = readFileSync(f, 'utf8');
      expect(text.includes('#excalidraw-patch:'), f).toBe(false);
      expect(text, f).toMatch(/url\("?excalidraw-patch\/[0-9a-f]{12}\.png"?\)/);
    }
  }, 120_000);

  it('writes the used: false manifest for a root that never imports the package', async () => {
    const root = fixture('unused', { 'main.js': 'console.log(1);\n' });
    expect(await run(root, join(root, 'dist'))).toEqual({ used: false, version: PINNED.version, files: {}, rows: [], assets: [], fonts: [] });
  }, 120_000);
});

// @vitest-environment node
// @trace FR-DIAGRAM-2
// The patch table over the installed 0.18.1 files: a clean apply; each code from a tampered copy (another version, one
// byte changed per target, each row's anchor altered, a row removed, a ?query id, a dist/dev/ id, a second package
// root, a \0 id, a double load, an SVG with a script, an onload attribute or an href, a PNG without its signature);
// the CSS check over the three quote forms and upper case; counters and manifest lists reset on buildStart; the
// manifest checked against ROWS, PINNED and FONTS.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  ASSET_COUNT, CSS_DATA_URL, type Emit, FONTS, FONT_OUT, PINNED, type PatchError, ROWS, TARGETS, type Target, applyRows, checkAsset,
  checkGraph, checkLoads, checkManifest, checkOutput, checkRows, decodeDataUrl, excalidrawPatch, isUsed,
  packageCssDataUrls, packageRoot, verifyPin, verifyVersion,
} from './excalidraw-patch';

const root = packageRoot(join(import.meta.dirname, '..'));
const read = (t: Target) => readFileSync(join(root, t));
const collect = () => {
  const assets: { ext: string; bytes: Buffer }[] = [];
  const emit: Emit = (ext, bytes) => {
    assets.push({ ext, bytes });
    return `/assets/excalidraw-patch/x${assets.length}.${ext}`;
  };
  return { assets, emit };
};
const code = (fn: () => unknown): string | null => {
  try {
    fn();
    return null;
  } catch (e) {
    return (e as PatchError).code ?? 'no code';
  }
};
const allLoaded = () => new Map(TARGETS.map((t) => [join(root, t), 1]));
const allIds = new Set(ROWS.map((r) => r.id));

describe('on the installed files', () => {
  it('pins the version and every target, and applies every row with its expected count', () => {
    expect(JSON.parse(readFileSync(join(root, 'package.json'), 'utf8')).version).toBe(PINNED.version);
    const seen = new Set<string>();
    for (const t of TARGETS) {
      expect(code(() => verifyPin(t, read(t)))).toBeNull();
      for (const a of applyRows(t, read(t).toString('utf8'), collect().emit).applied) seen.add(a.id);
    }
    expect(seen).toEqual(allIds);
    expect(ROWS).toHaveLength(9);
  });

  it('leaves no esm.sh, no data: <img>, no data: cursor and no CSS data: URL; emits 5 PNG and 2 SVG CSS assets', () => {
    const chunk = applyRows('dist/prod/chunk-K2UTITRG.js', read('dist/prod/chunk-K2UTITRG.js').toString('utf8'), collect().emit).code;
    expect(chunk).not.toContain('esm.sh');
    expect(chunk).not.toMatch(/\.src=`data:/);
    expect(chunk).not.toContain('toDataURL');
    const index = applyRows('dist/prod/index.js', read('dist/prod/index.js').toString('utf8'), collect().emit).code;
    expect(index).not.toContain('url(${i}) 4 4');
    expect(index).not.toContain('$e,jp,$e');
    expect(index).not.toContain('wc,vc');
    const { emit, assets } = collect();
    const css = applyRows('dist/prod/index.css', read('dist/prod/index.css').toString('utf8'), emit).code;
    expect([...css.matchAll(CSS_DATA_URL)]).toHaveLength(0);
    expect(assets.filter((a) => a.ext === 'png')).toHaveLength(5);
    expect(assets.filter((a) => a.ext === 'svg')).toHaveLength(2);
  });

  it('decodes real SVG and PNG files that pass the asset check', () => {
    for (const t of TARGETS) {
      const { emit, assets } = collect();
      applyRows(t, read(t).toString('utf8'), emit);
      for (const a of assets) expect(code(() => checkAsset(a.ext as 'svg' | 'png', a.bytes))).toBeNull();
    }
  });

  it('lists the canvas family\'s 7 font files, all present in the package', () => {
    expect(FONTS).toHaveLength(7);
    for (const f of FONTS) expect(readFileSync(join(root, 'dist/prod/fonts/Excalifont', f)).subarray(0, 4).toString('latin1')).toBe('wOF2');
  });
});

describe('fails closed with its code', () => {
  it('patch_version: another version', () => {
    expect(code(() => verifyVersion('0.18.0'))).toBe('patch_version');
    expect(code(() => verifyVersion(PINNED.version))).toBeNull();
  });

  it('patch_sha256: one byte changed in each target', () => {
    for (const t of TARGETS) {
      const bytes = Buffer.from(read(t));
      const at = Math.floor(bytes.length / 2);
      bytes[at] = (bytes[at] ?? 0) ^ 1;
      expect(code(() => verifyPin(t, bytes)), t).toBe('patch_sha256');
    }
  });

  it('patch_anchor: each row\'s anchor altered so its count changes (fewer or more)', () => {
    for (const row of ROWS) {
      const original = read(row.file).toString('utf8');
      for (const e of row.edits) {
        const fewer = typeof e.find === 'string' ? original.replace(e.find, `${e.find.slice(0, 2)} ${e.find.slice(2)}`) : original.replace(new RegExp(e.find.source), 'ALTERED');
        expect(code(() => applyRows(row.file, fewer, collect().emit)), row.id).toBe('patch_anchor');
        const sample = typeof e.find === 'string' ? e.find : (original.match(new RegExp(e.find.source))?.[0] ?? '');
        expect(code(() => applyRows(row.file, `${original}\n${sample}`, collect().emit)), `${row.id} more`).toBe('patch_anchor');
      }
    }
  });

  it('patch_row_missing: a row not applied, a target never loaded', () => {
    const ids = new Set(allIds);
    ids.delete('context-menu-library');
    expect(code(() => checkRows(ids))).toBe('patch_row_missing');
    const loads = allLoaded();
    loads.delete(join(root, 'dist/prod/index.css'));
    expect(code(() => checkLoads(root, loads))).toBe('patch_row_missing');
  });

  it('patch_double_load: a target loaded twice', () => {
    const twice = allLoaded();
    twice.set(join(root, 'dist/prod/index.js'), 2);
    expect(code(() => checkLoads(root, twice))).toBe('patch_double_load');
  });

  it('patch_module_outside: a ?query id, a dist/dev/ id, a second package root, a \\0 id, Windows separators', () => {
    const ok = join(root, 'dist/prod/index.js');
    expect(code(() => checkGraph(root, [ok, join(root, 'node_modules/nanoid/index.js')]))).toBeNull();
    for (const bad of [
      `${ok}?inline`, join(root, 'dist/dev/index.js'), `\0${ok}`,
      '/elsewhere/node_modules/x/node_modules/@excalidraw/excalidraw/dist/prod/chunk-K2UTITRG.js',
      'C:\\elsewhere\\node_modules\\@excalidraw\\excalidraw\\dist\\prod\\index.js',
    ])
      expect(code(() => checkGraph(root, [bad])), bad).toBe('patch_module_outside');
  });

  it('decides `used` by the marker in any id or any load', () => {
    expect(isUsed(['/app/src/main.tsx'], new Map())).toBe(false);
    expect(isUsed(['\0/x/@excalidraw/excalidraw/dist/prod/index.js?x'], new Map())).toBe(true);
    expect(isUsed(['C:\\x\\@excalidraw\\excalidraw\\dist\\prod\\index.js'], new Map())).toBe(true);
    expect(isUsed([], new Map([['x', 1]]))).toBe(true);
  });

  it('patch_asset: an SVG with a script, an onload attribute or an href; a PNG without its signature', () => {
    for (const svg of ['<svg><script>x</script></svg>', '<svg onload="x()"></svg>', '<svg><a href="https://e.invalid">x</a></svg>', '<html></html>'])
      expect(code(() => checkAsset('svg', Buffer.from(svg))), svg).toBe('patch_asset');
    expect(code(() => checkAsset('png', Buffer.from('GIF89a')))).toBe('patch_asset');
    expect(code(() => decodeDataUrl('data:text/html,<p>'))).toBe('patch_asset');
  });

  it('patch_output: esm.sh anywhere; a CSS data: URL in a package rule in any quote form or case; a copy of the package\'s CSS data: URL; the chunk in an unused build', () => {
    expect(code(() => checkOutput([{ fileName: 'assets/deep/a.js', text: 'x="https://esm.sh/y"' }], true))).toBe('patch_output');
    for (const css of ['.excalidraw a{b:url(data:image/png;base64,AA)}', ".excalidraw a{b:url('data:x')}", '.excalidraw a{b:url("data:x")}', '.EXCALIDRAW a{b:URL( "DATA:x")}'])
      expect(code(() => checkOutput([{ fileName: 'a.css', text: css }], true)), css).toBe('patch_output');
    expect(code(() => checkOutput([{ fileName: 'a.css', text: '.excalidraw a{b:url("/assets/x.png")}' }], true))).toBeNull();
    // Another stylesheet's data: literal (the vendored library's mask) is WEB-UI FR-UI-9's.
    expect(code(() => checkOutput([{ fileName: 'a.css', text: '.acme-table th{mask:url("data:image/svg+xml,<svg/>")}' }], true))).toBeNull();
    const pkg = packageCssDataUrls(read('dist/prod/index.css').toString('utf8'));
    expect(pkg).toHaveLength(7);
    expect(code(() => checkOutput([{ fileName: 'b.css', text: `.x{background:url(${pkg[0]}AAAA)}` }], true, pkg))).toBe('patch_output');
    expect(code(() => checkOutput([{ fileName: 'c.js', text: 'window.EXCALIDRAW_ASSET_PATH' }], false))).toBe('patch_output');
    expect(code(() => checkOutput([{ fileName: 'c.js', text: 'window.EXCALIDRAW_ASSET_PATH' }], true))).toBeNull();
  });

  it('checks the manifest against ROWS, PINNED and FONTS', () => {
    const good = {
      used: true, version: PINNED.version, files: { ...PINNED.files },
      rows: ROWS.map((r) => ({ id: r.id, file: r.file, matches: r.edits.map((e) => e.count) })),
      assets: [] as string[], fonts: FONTS.map((f) => `${FONT_OUT}/${f}`),
    };
    expect(code(() => checkManifest({ ...good, assets: good.assets.slice(1) }))).toBe('patch_output');
    good.assets = Array.from({ length: ASSET_COUNT }, (_, i) => `assets/excalidraw-patch/${i}.png`);
    expect(code(() => checkManifest(good))).toBeNull();
    expect(code(() => checkManifest({ ...good, rows: good.rows.slice(1) }))).toBe('patch_output');
    expect(code(() => checkManifest({ ...good, fonts: good.fonts.slice(1) }))).toBe('patch_output');
    expect(code(() => checkManifest({ ...good, files: { ...good.files, 'dist/prod/index.js': 'x' } }))).toBe('patch_output');
  });
});

describe('buildStart resets (hardening (a))', () => {
  it('a second build with the same plugin instance starts from empty counters and lists', () => {
    const plugin = excalidrawPatch();
    const hook = <T>(h: unknown): T => (typeof h === 'function' ? h : (h as { handler: T }).handler) as T;
    hook<(c: unknown) => void>(plugin.configResolved)({ base: '/', root: join(import.meta.dirname, '..') });
    const ctx = { emitFile: () => 'id', getModuleIds: () => [][Symbol.iterator]() };
    const load = hook<(this: unknown, id: string) => string | null>(plugin.load);
    const start = hook<(this: unknown) => void>(plugin.buildStart);
    for (let i = 0; i < 2; i += 1) {
      start.call(ctx);
      for (const t of TARGETS) expect(typeof load.call(ctx, join(root, t))).toBe('string');
    }
    start.call(ctx);
    expect(code(() => load.call(ctx, join(root, 'dist/prod/index.js')))).toBeNull();
    expect(code(() => load.call(ctx, join(root, 'dist/prod/index.js')))).toBe('patch_double_load');
  });
});

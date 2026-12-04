// Spike excalidraw-csp, patched build: README P7(b). The patch table applies cleanly to the installed 0.18.1 files and
// fails closed on an altered anchor, another sha256, a missing target, a module outside the pinned dist/prod/, and a
// CSS data: URL in any quote form.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  CSS_DATA_URL, type Emit, ROWS, TARGETS, type Target, applyRows, checkBuild, checkOutput, decodeDataUrl, packageRoot,
  verifyPin,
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
const allLoaded = () => new Map(TARGETS.map((t) => [join(root, t), 1]));
const allIds = new Set(ROWS.map((r) => r.id));

describe('excalidraw-patch on the installed files', () => {
  it('pins and applies every row with its expected count', () => {
    const seen = new Set<string>();
    for (const t of TARGETS) {
      const bytes = read(t);
      expect(() => verifyPin(t, bytes)).not.toThrow();
      const { applied } = applyRows(t, bytes.toString('utf8'), collect().emit);
      for (const a of applied) seen.add(a.id);
    }
    expect(seen).toEqual(allIds);
  });

  it('leaves no esm.sh, no data: <img>, no data: cursor and no CSS data: URL', () => {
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

  it('decodes SVGs and the PNG to real files', () => {
    for (const t of TARGETS) {
      const { emit, assets } = collect();
      applyRows(t, read(t).toString('utf8'), emit);
      for (const a of assets) {
        if (a.ext === 'svg') expect(a.bytes.toString('utf8')).toMatch(/^<svg[\s>]/);
        else expect([...a.bytes.subarray(0, 8)]).toEqual([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
      }
    }
  });
});

describe('excalidraw-patch fails closed', () => {
  it('on another sha256', () => {
    const bytes = Buffer.concat([read('dist/prod/index.js'), Buffer.from('\n')]);
    expect(() => verifyPin('dist/prod/index.js', bytes)).toThrow(/sha256/);
  });

  it('on an altered anchor of every row', () => {
    for (const row of ROWS) {
      const original = read(row.file).toString('utf8');
      for (const e of row.edits) {
        const altered = typeof e.find === 'string'
          ? original.replace(e.find, `${e.find.slice(0, 2)} ${e.find.slice(2)}`)
          : original.replace(new RegExp(e.find.source), 'ALTERED');
        expect(() => applyRows(row.file, altered, collect().emit), row.id).toThrow(new RegExp(row.id));
      }
    }
  });

  it('on a missing target or a row not applied', () => {
    const loads = allLoaded();
    loads.delete(join(root, 'dist/prod/index.css'));
    expect(() => checkBuild(root, [], loads, allIds)).toThrow(/index\.css loaded 0/);
    const ids = new Set(allIds);
    ids.delete('context-menu-library');
    expect(() => checkBuild(root, [], allLoaded(), ids)).toThrow(/context-menu-library/);
  });

  it('on a query-suffixed target, a dist/dev/ module or a second package root', () => {
    const ok = join(root, 'dist/prod/index.js');
    expect(() => checkBuild(root, [ok], allLoaded(), allIds)).not.toThrow();
    expect(() => checkBuild(root, [`${ok}?inline`], allLoaded(), allIds)).toThrow(/query/);
    expect(() => checkBuild(root, [join(root, 'dist/dev/index.js')], allLoaded(), allIds)).toThrow(/outside/);
    const second = '/elsewhere/node_modules/x/node_modules/@excalidraw/excalidraw/dist/prod/chunk-K2UTITRG.js';
    expect(() => checkBuild(root, [second], allLoaded(), allIds)).toThrow(/outside/);
    expect(() => checkBuild(root, [`\0${ok}`], allLoaded(), allIds)).toThrow(/outside/);
    const twice = allLoaded();
    twice.set(ok, 2);
    expect(() => checkBuild(root, [], twice, allIds)).toThrow(/loaded 2/);
  });

  it('on esm.sh or a CSS data: URL in any quote form in the output', () => {
    expect(() => checkOutput([{ fileName: 'a.js', text: 'x="https://esm.sh/y"' }])).toThrow(/esm\.sh/);
    for (const css of ['a{b:url(data:image/png;base64,AA)}', "a{b:url('data:x')}", 'a{b:url("data:x")}', 'a{b:URL( "DATA:x")}'])
      expect(() => checkOutput([{ fileName: 'a.css', text: css }]), css).toThrow(/data:/);
    expect(() => checkOutput([{ fileName: 'a.css', text: 'a{b:url("/assets/x.png")}' }])).not.toThrow();
  });

  it('decodes only image data: URLs', () => {
    expect(decodeDataUrl('data:image/svg+xml,<svg fill="%23fff"/>').bytes.toString()).toBe('<svg fill="#fff"/>');
    expect(() => decodeDataUrl('data:text/html,<p>')).toThrow(/unsupported/);
  });
});

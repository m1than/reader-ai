// WEB-DIAGRAM FR-DIAGRAM-2, FR-DIAGRAM-3, FR-DIAGRAM-4: a build-time patch of @excalidraw/excalidraw 0.18.1 so that it
// runs under the app's CSP unchanged (ADR-0047 Decision 1). The patch is data (PINNED, ROWS, FONTS) plus functions over
// it; the Vite plugin at the end applies it in the `load` hook and fails the build closed on any mismatch. Moved from
// spikes/excalidraw-csp/patch/ with the result review's hardening. Build only: `vite dev`, Storybook dev and Vitest
// run the unpatched package.
import { createHash } from 'node:crypto';
import { readFileSync, realpathSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join, posix } from 'node:path';
import type { Plugin } from 'vite';

/** The one build this table was written against (`npm ci` from web/package-lock.json). */
export const PINNED = {
  version: '0.18.1',
  files: {
    'dist/prod/chunk-K2UTITRG.js': '72b54e8e9b3c17c69f1dd5e40203bfaed62313bc611b86ecb8a1625a12562e51',
    'dist/prod/index.js': '7f651063487849c79a8cdedc3aa6bd04c6b0c717ee63959116f1f12dbc0a51b8',
    'dist/prod/index.css': 'e72092760bae272ebe075bdadaff7f82909d318c5d819313185b19e99be31e49',
  },
} as const;
export type Target = keyof typeof PINNED.files;
export const TARGETS = Object.keys(PINNED.files) as Target[];

/** FR-DIAGRAM-4: the canvas family's files (Excalifont, read at Red from dist/prod/fonts/Excalifont/), emitted where
 * the package requests them: `<EXCALIDRAW_ASSET_PATH>fonts/Excalifont/<file>`. */
export const FONT_DIR = 'dist/prod/fonts/Excalifont';
export const FONTS = [
  'Excalifont-Regular-349fac6ca4700ffec595a7150a0d1e1d.woff2',
  'Excalifont-Regular-3f2c5db56cc93c5a6873b1361d730c16.woff2',
  'Excalifont-Regular-41b173a47b57366892116a575a43e2b6.woff2',
  'Excalifont-Regular-623ccf21b21ef6b3a0d87738f77eb071.woff2',
  'Excalifont-Regular-a88b72a24fb54c9f94e3b5fdaa7481c9.woff2',
  'Excalifont-Regular-b9dcf9d2e50a1eaf42fc664b50a3fd0d.woff2',
  'Excalifont-Regular-be310b9bcd4f1a43f571c46df7809174.woff2',
] as const;
export const FONT_OUT = 'assets/excalidraw/fonts/Excalifont';
export const ASSET_OUT = 'assets/excalidraw-patch';
export const MANIFEST = '.vite/excalidraw-patch.json';
export const ASSET_COUNT = 7;

export const CODES = [
  'patch_version', 'patch_sha256', 'patch_anchor', 'patch_row_missing', 'patch_module_outside', 'patch_double_load',
  'patch_output', 'patch_asset',
] as const;
export type Code = (typeof CODES)[number];

/** Every failure names its code, so `vite build` exits non-zero with a reason a test can match. */
export class PatchError extends Error {
  readonly code: Code;
  constructor(code: Code, message: string) {
    super(`excalidraw-patch ${code}: ${message}`);
    this.code = code;
  }
}
const fail = (code: Code, message: string): never => {
  throw new PatchError(code, message);
};

/** Writes an asset decoded from the package's own bytes and returns the URL the patched code uses for it. */
export type Emit = (ext: 'svg' | 'png', bytes: Buffer) => string;

export interface Edit {
  find: string | RegExp;
  count: number;
  replace: string | ((emit: Emit, ...groups: (string | undefined)[]) => string);
}
export interface Row { id: string; file: Target; finding: string; edits: Edit[] }

/** A data: URL as written in the package, decoded to the file it stands for. */
export const decodeDataUrl = (url: string): { ext: 'svg' | 'png'; bytes: Buffer } => {
  const m = /^data:(image\/svg\+xml|image\/png)(;base64)?,\s?([\s\S]*)$/.exec(url);
  if (m === null) return fail('patch_asset', `unsupported data: URL ${url.slice(0, 40)}`);
  const [, type, b64, body = ''] = m;
  return {
    ext: type === 'image/png' ? 'png' : 'svg',
    bytes: b64 ? Buffer.from(body, 'base64') : Buffer.from(decodeURIComponent(body), 'utf8'),
  };
};

/** A CSS data: URL in any quote form or case. */
export const CSS_DATA_URL = /url\(\s*["']?\s*data:/gi;

export const ROWS: readonly Row[] = [
  {
    id: 'font-fallback-push', file: 'dist/prod/chunk-K2UTITRG.js', finding: 'F1',
    edits: [{ find: 'return r.push(new URL(n,jn.ASSETS_FALLBACK_URL)),r}', count: 1, replace: 'return r}' }],
  },
  {
    id: 'font-fallback-const', file: 'dist/prod/chunk-K2UTITRG.js', finding: 'F1',
    edits: [{
      find: 'P(jn,"ASSETS_FALLBACK_URL",`https://esm.sh/${M.PKG_NAME?`${M.PKG_NAME}@${M.PKG_VERSION}`:"@excalidraw/excalidraw"}/dist/prod/`);',
      count: 1,
      replace: 'P(jn,"ASSETS_FALLBACK_URL",null);',
    }],
  },
  {
    id: 'module-img-data', file: 'dist/prod/chunk-K2UTITRG.js', finding: 'F2',
    edits: [{
      // `<img>.src = `data:${H.svg},${encodeURIComponent('<svg…>')}`` (two are written with a space after the comma).
      find: /\.src=`data:\$\{H\.svg\}, ?\$\{encodeURIComponent\('(<svg[^']*)'\)\}`/g,
      count: 4,
      replace: (emit, svg = '') => `.src=${JSON.stringify(emit('svg', Buffer.from(svg, 'utf8')))}`,
    }],
  },
  {
    id: 'eraser-cursor', file: 'dist/prod/chunk-K2UTITRG.js', finding: 'F3',
    edits: [{
      // The whole body of Yb (two callers: the cursor function, and index.js on a theme change as `cd`).
      find: 'Yb=(e,t)=>{let r=()=>{let o=t===ke.DARK;Ct=document.createElement("canvas"),Ct.theme=t,Ct.height=20,Ct.width=20;let i=Ct.getContext("2d");i.lineWidth=1,i.beginPath(),i.arc(Ct.width/2,Ct.height/2,5,0,2*Math.PI),i.fillStyle=o?Ei.black:Ei.white,i.fill(),i.strokeStyle=o?Ei.white:Ei.black,i.stroke(),D2=Ct.toDataURL(H.svg)};(!Ct||Ct.theme!==t)&&r(),Jb(e,`url(${D2}) ${20/2} ${20/2}, auto`)}',
      count: 1,
      replace: 'Yb=(e,t)=>{Jb(e,mo.CROSSHAIR)}',
    }],
  },
  {
    id: 'laser-cursor', file: 'dist/prod/chunk-K2UTITRG.js', finding: 'F3',
    edits: [{ find: '{let n=t.theme===ke.LIGHT?Ab:Kb;e.style.cursor=`url(${n}), auto`}', count: 1, replace: '{e.style.cursor=mo.CROSSHAIR}' }],
  },
  {
    id: 'image-preview-cursor', file: 'dist/prod/index.js', finding: 'F3',
    edits: [{ find: 'this.state.pendingImageElementId&&Te(this.interactiveCanvas,`url(${i}) 4 4, auto`)', count: 1, replace: 'void 0' }],
  },
  {
    id: 'css-data-urls', file: 'dist/prod/index.css', finding: 'F3',
    edits: [{
      find: /url\((?:'(data:[^']*)'|"(data:[^"]*)"|(data:[^)'"]*))\)/g,
      count: 7,
      replace: (emit, a, b, c) => {
        const { ext, bytes } = decodeDataUrl((a ?? b ?? c) as string);
        return `url(${JSON.stringify(emit(ext, bytes))})`;
      },
    }],
  },
  {
    id: 'context-menu-library', file: 'dist/prod/index.js', finding: 'F4',
    edits: [{ find: '$p,$e,jp,$e,up,gp', count: 1, replace: '$p,$e,up,gp' }],
  },
  {
    id: 'context-menu-copy-svg', file: 'dist/prod/index.js', finding: 'exportToSvg',
    edits: [
      { find: 'r.push(wc,vc)', count: 1, replace: 'r.push(wc)' },
      { find: '[Qp,$e,wc,vc,Tc', count: 1, replace: '[Qp,$e,wc,Tc' },
    ],
  },
];

export const sha256 = (b: Buffer | string): string => createHash('sha256').update(b).digest('hex');

/** The file is the pinned one. */
export const verifyPin = (file: Target, bytes: Buffer): void => {
  const h = sha256(bytes);
  if (h !== PINNED.files[file]) fail('patch_sha256', `${file} sha256 ${h} is not the pinned ${PINNED.files[file]}`);
};

/** The installed version is the pinned one. */
export const verifyVersion = (version: string): void => {
  if (version !== PINNED.version) fail('patch_version', `@excalidraw/excalidraw ${version}, pinned ${PINNED.version}`);
};

const countOf = (code: string, find: string | RegExp): number =>
  typeof find === 'string' ? code.split(find).length - 1 : [...code.matchAll(find)].length;

/** Every row of the file, each edit with exactly its expected number of matches. */
export const applyRows = (file: Target, code: string, emit: Emit, rows: readonly Row[] = ROWS) => {
  const applied: { id: string; matches: number[] }[] = [];
  let out = code;
  for (const row of rows.filter((r) => r.file === file)) {
    const matches: number[] = [];
    for (const e of row.edits) {
      const n = countOf(out, e.find);
      if (n !== e.count) fail('patch_anchor', `${row.id} expected ${e.count} match(es) in ${file}, found ${n}`);
      const { replace } = e;
      out = typeof replace === 'string'
        ? typeof e.find === 'string' ? out.split(e.find).join(replace) : out.replace(e.find, () => replace)
        : out.replace(e.find, (_m: string, ...g: unknown[]) =>
            replace(emit, ...g.filter((x): x is string | undefined => typeof x === 'string' || x === undefined)));
      matches.push(n);
    }
    applied.push({ id: row.id, matches });
  }
  return { code: out, applied };
};

const PNG_SIGNATURE = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
/** An emitted asset is what it claims: an SVG without script, handler or href; a PNG with its signature. */
export const checkAsset = (ext: 'svg' | 'png', bytes: Buffer): void => {
  if (ext === 'png') {
    if (!PNG_SIGNATURE.every((b, i) => bytes[i] === b)) fail('patch_asset', 'a PNG without its signature');
    return;
  }
  const text = bytes.toString('utf8');
  if (!/^<svg[\s>]/.test(text)) fail('patch_asset', 'an SVG that does not start with <svg');
  if (/<script/i.test(text)) fail('patch_asset', 'an SVG with a <script>');
  if (/\son[a-z]+\s*=/i.test(text)) fail('patch_asset', 'an SVG with an on…= attribute');
  if (/href/i.test(text)) fail('patch_asset', 'an SVG with an href');
};

const slash = (p: string): string => p.split('\\').join('/');
const MARKER = '@excalidraw/excalidraw/';
const DIST_MARKER = '@excalidraw/excalidraw/dist/';

/** `used` (FR-DIAGRAM-2): a module id names the package at any root (either separator, \0 and query ids included),
 * or a target was loaded. */
export const isUsed = (moduleIds: readonly string[], loads: ReadonlyMap<string, number>): boolean =>
  moduleIds.some((id) => slash(id).includes(MARKER)) || [...loads.values()].some((n) => n > 0);

/** The module graph holds only the pinned root's dist/prod/ (no query, no \0, no second root, no dist/dev/). */
export const checkGraph = (root: string, moduleIds: readonly string[]): void => {
  const prod = `${slash(root)}/dist/prod/`;
  for (const raw of moduleIds) {
    const id = slash(raw);
    if (!id.includes(DIST_MARKER)) continue;
    if (id.startsWith('\0') || id.includes('?') || !id.startsWith(prod))
      fail('patch_module_outside', `module outside the pinned dist/prod/ or with a query: ${raw}`);
  }
};

/** In a build that uses the package: every row applied, each target loaded exactly once. */
export const checkRows = (appliedIds: ReadonlySet<string>, rows: readonly Row[] = ROWS): void => {
  const missing = rows.filter((r) => !appliedIds.has(r.id)).map((r) => r.id);
  if (missing.length > 0) fail('patch_row_missing', `rows not applied: ${missing.join(', ')}`);
};
export const checkLoads = (root: string, loads: ReadonlyMap<string, number>): void => {
  for (const t of TARGETS) {
    const n = loads.get(join(root, t)) ?? 0;
    if (n > 1) fail('patch_double_load', `${t} loaded ${n} times in one build`);
    if (n === 0) fail('patch_row_missing', `${t} was never loaded, so its rows were not applied`);
  }
};

/** The package's own CSS data: URLs as written in its index.css (their first 64 characters), to find any copy. */
export const packageCssDataUrls = (css: string): string[] =>
  [...css.matchAll(/url\(\s*["']?\s*(data:[^)"']{0,64})/gi)].map((m) => m[1] as string);

/** CSS rules (`selector { declarations }`) whose selector names the package (`excalidraw`) and hold a data: URL. */
const excalidrawRulesWithData = (css: string): string[] =>
  [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter((m) => /excalidraw/i.test(m[1] ?? '') && [...(m[2] ?? '').matchAll(CSS_DATA_URL)].length > 0)
    .map((m) => (m[1] ?? '').trim().slice(0, 80));

/**
 * The output: no esm.sh; no CSS data: URL in a rule of the package (a selector naming `excalidraw`) nor any of the
 * package's own CSS data: URLs anywhere (other stylesheets' data: literals are WEB-UI FR-UI-9's: the library's mask);
 * in a build that does not use the package, no copy of its chunk either.
 */
export const checkOutput = (
  files: readonly { fileName: string; text: string }[],
  used: boolean,
  packageDataUrls: readonly string[] = [],
): void => {
  for (const f of files) {
    if (!/\.(js|mjs|css)$/.test(f.fileName)) continue;
    if (f.text.includes('esm.sh')) fail('patch_output', `esm.sh in ${f.fileName}`);
    if (f.fileName.endsWith('.css')) {
      const rules = excalidrawRulesWithData(f.text);
      if (rules.length > 0) fail('patch_output', `a CSS data: URL in ${f.fileName} (${rules[0]})`);
      const copy = packageDataUrls.find((u) => f.text.includes(u));
      if (copy !== undefined) fail('patch_output', `the package's CSS data: URL ${copy.slice(0, 30)}… in ${f.fileName}`);
    }
    if (!used && !f.fileName.endsWith('.css') && f.text.includes('EXCALIDRAW_ASSET_PATH'))
      fail('patch_output', `${f.fileName} holds the package's chunk in a build that does not use the package`);
  }
};

export interface Manifest {
  used: boolean;
  version: string;
  files: Record<string, string>;
  rows: { id: string; file: Target; matches: number[] }[];
  assets: string[];
  fonts: string[];
}
const emptyManifest = (version: string): Manifest => ({ used: false, version, files: {}, rows: [], assets: [], fonts: [] });

/** The manifest of a build that uses the package agrees with the imported ROWS, PINNED and FONTS (never a copy). */
export const checkManifest = (m: Manifest, rows: readonly Row[] = ROWS): void => {
  const want = rows.map((r) => `${r.file}|${r.id}|${r.edits.map((e) => e.count).join(',')}`).sort();
  const got = m.rows.map((r) => `${r.file}|${r.id}|${r.matches.join(',')}`).sort();
  if (JSON.stringify(want) !== JSON.stringify(got)) fail('patch_output', `manifest rows ${got.join(' ')} differ from ROWS`);
  if (m.version !== PINNED.version) fail('patch_output', `manifest version ${m.version}`);
  if (JSON.stringify(Object.entries(m.files).sort()) !== JSON.stringify(Object.entries(PINNED.files).sort()))
    fail('patch_output', 'manifest sha256 differ from PINNED');
  // The distinct files decoded from the package's data: URLs (by content hash; measured at Green: 7).
  if (m.assets.length !== ASSET_COUNT) fail('patch_output', `manifest lists ${m.assets.length} assets, expected ${ASSET_COUNT}`);
  const fonts = FONTS.map((f) => `${FONT_OUT}/${f}`);
  if (JSON.stringify([...m.fonts].sort()) !== JSON.stringify([...fonts].sort())) fail('patch_output', 'manifest fonts differ from FONTS');
};

/** The installed package's root (realpath), resolved the way the build resolves it from `from`. */
export const packageRoot = (from: string): string => {
  const req = createRequire(join(from, 'package.json'));
  return realpathSync(dirname(dirname(dirname(req.resolve('@excalidraw/excalidraw')))));
};

/** A CSS row's placeholder; `generateBundle` writes the path relative to the stylesheet that holds it. */
const CSS_PLACEHOLDER = '#excalidraw-patch:';
const CSS_PLACEHOLDER_RE = /#excalidraw-patch:([A-Za-z0-9_./-]+)/g;

export interface PatchOptions {
  /** Tests only: replaces the file reader (to tamper bytes without touching node_modules). */
  read?: (path: string) => Buffer;
  /** Tests only: replaces the table. */
  rows?: readonly Row[];
}

export const excalidrawPatch = (options: PatchOptions = {}): Plugin => {
  const read = options.read ?? ((p: string) => readFileSync(p));
  const rows = options.rows ?? ROWS;
  let root = '';
  let base = '/';
  let version = '';
  let packageData: string[] = [];
  const loads = new Map<string, number>();
  const appliedIds = new Set<string>();
  let used = false;
  let manifest = emptyManifest('');
  return {
    name: 'excalidraw-patch',
    apply: 'build',
    enforce: 'pre',
    configResolved(config) {
      base = config.base;
      root = packageRoot(config.root);
      version = (JSON.parse(read(join(root, 'package.json')).toString('utf8')) as { version: string }).version;
      verifyVersion(version);
      packageData = packageCssDataUrls(read(join(root, 'dist/prod/index.css')).toString('utf8'));
    },
    buildStart() {
      // Hardening (a): a watch rebuild starts from nothing.
      loads.clear();
      appliedIds.clear();
      used = false;
      manifest = emptyManifest(version);
      verifyVersion(version);
    },
    load(id) {
      const path = id.split('?')[0] as string;
      const target = TARGETS.find((t) => path === join(root, t));
      if (target === undefined) return null;
      const n = (loads.get(path) ?? 0) + 1;
      loads.set(path, n);
      if (n > 1) fail('patch_double_load', `${target} loaded twice in one build`);
      const bytes = read(path);
      verifyPin(target, bytes);
      manifest.files[target] = sha256(bytes);
      const css = target.endsWith('.css');
      const emit: Emit = (ext, data) => {
        checkAsset(ext, data);
        const fileName = `${ASSET_OUT}/${sha256(data).slice(0, 12)}.${ext}`;
        if (!manifest.assets.includes(fileName)) {
          this.emitFile({ type: 'asset', fileName, source: data });
          manifest.assets.push(fileName);
        }
        return css ? `${CSS_PLACEHOLDER}${fileName}` : `${base}${fileName}`;
      };
      const { code, applied } = applyRows(target, bytes.toString('utf8'), emit, rows);
      for (const a of applied) {
        appliedIds.add(a.id);
        manifest.rows.push({ ...a, file: target });
      }
      return code;
    },
    buildEnd(error) {
      if (error) return;
      const ids = [...this.getModuleIds()];
      used = isUsed(ids, loads);
      checkGraph(root, ids);
      if (!used) return;
      checkRows(appliedIds, rows);
      checkLoads(root, loads);
    },
    // `order: 'post'`: after Vite's CSS plugin, which with `build.cssCodeSplit: false` emits the one stylesheet in its
    // own generateBundle (code review round 1: a normal-order hook never saw it, and the build exited 0).
    generateBundle: {
      order: 'post',
      handler(_options, bundle) {
      for (const f of Object.values(bundle)) {
        if (f.type !== 'asset' || !f.fileName.endsWith('.css') || typeof f.source !== 'string') continue;
        const dir = posix.dirname(f.fileName);
        f.source = f.source.replace(CSS_PLACEHOLDER_RE, (_m, file: string) => posix.relative(dir, file));
      }
      const texts = Object.values(bundle).map((f) => ({
        fileName: f.fileName,
        text: f.type === 'chunk' ? f.code : typeof f.source === 'string' ? f.source : Buffer.from(f.source).toString('utf8'),
      }));
      if (texts.some((t) => t.text.includes(CSS_PLACEHOLDER))) fail('patch_output', 'a CSS placeholder left in the output');
      checkOutput(texts, used, packageData);
      if (used) {
        for (const font of FONTS) {
          const fileName = `${FONT_OUT}/${font}`;
          this.emitFile({ type: 'asset', fileName, source: read(join(root, FONT_DIR, font)) });
          manifest.fonts.push(fileName);
        }
        manifest.used = true;
        // Deterministic: rows in table order, assets sorted, files in TARGETS order (load order varies by build).
        const order = new Map(rows.map((r, i) => [r.id, i]));
        manifest.rows.sort((a, b) => (order.get(a.id) ?? 0) - (order.get(b.id) ?? 0));
        manifest.assets.sort();
        manifest.files = Object.fromEntries(TARGETS.filter((t) => t in manifest.files).map((t) => [t, manifest.files[t] as string]));
        checkManifest(manifest, rows);
      } else {
        manifest = emptyManifest(version);
      }
      this.emitFile({ type: 'asset', fileName: MANIFEST, source: `${JSON.stringify(manifest, null, 2)}\n` });
      },
    },
  };
};

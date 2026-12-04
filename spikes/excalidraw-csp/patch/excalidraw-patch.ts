// Spike excalidraw-csp, patched build (README "Patched build"): a build-time patch of @excalidraw/excalidraw 0.18.1
// so that it runs under the app CSP unchanged. The patch is data (PINNED, ROWS) plus functions over it; the Vite
// plugin at the end applies it in the `load` hook and fails the build closed on any mismatch. Never imported by
// shipped code.
import { createHash } from 'node:crypto';
import { readFileSync, realpathSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join, sep } from 'node:path';
import type { Plugin } from 'vite';

/** The one build this table was written against (`npm ci` from package-lock.json). */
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

/** Writes an asset decoded from the package's own bytes and returns the URL the patched code uses for it. */
export type Emit = (ext: 'svg' | 'png', bytes: Buffer) => string;

interface Edit {
  find: string | RegExp;
  count: number;
  replace: string | ((emit: Emit, ...groups: string[]) => string);
}
export interface Row { id: string; file: Target; finding: string; edits: Edit[] }

/** A data: URL as written in the package, decoded to the file it stands for. */
export const decodeDataUrl = (url: string): { ext: 'svg' | 'png'; bytes: Buffer } => {
  const m = /^data:(image\/svg\+xml|image\/png)(;base64)?,\s?([\s\S]*)$/.exec(url);
  if (m === null) throw new Error(`excalidraw-patch: unsupported data: URL ${url.slice(0, 40)}`);
  const [, type, b64, body = ''] = m;
  return { ext: type === 'image/png' ? 'png' : 'svg', bytes: b64 ? Buffer.from(body, 'base64') : Buffer.from(decodeURIComponent(body), 'utf8') };
};

/** CSS check (README step 5 and P7(c)): a data: URL in any quote form. */
export const CSS_DATA_URL = /url\(\s*["']?\s*data:/gi;

export const ROWS: Row[] = [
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

export const sha256 = (b: Buffer | string) => createHash('sha256').update(b).digest('hex');

/** Step 2: the file is the pinned one. */
export const verifyPin = (file: Target, bytes: Buffer) => {
  const h = sha256(bytes);
  if (h !== PINNED.files[file]) throw new Error(`excalidraw-patch: ${file} sha256 ${h} is not the pinned ${PINNED.files[file]}`);
};

const countOf = (code: string, find: string | RegExp) =>
  typeof find === 'string' ? code.split(find).length - 1 : [...code.matchAll(find)].length;

/** Step 3: every row of the file, each edit with exactly its expected number of matches. */
export const applyRows = (file: Target, code: string, emit: Emit) => {
  const applied: { id: string; matches: number[] }[] = [];
  let out = code;
  for (const row of ROWS.filter((r) => r.file === file)) {
    const matches: number[] = [];
    for (const e of row.edits) {
      const n = countOf(out, e.find);
      if (n !== e.count) throw new Error(`excalidraw-patch: ${row.id} expected ${e.count} match(es) in ${file}, found ${n}`);
      out = typeof e.replace === 'string'
        ? out.split(e.find as string).join(e.replace)
        : out.replace(e.find, (_m: string, ...g: unknown[]) =>
            (e.replace as (emit: Emit, ...groups: string[]) => string)(emit, ...(g.filter((x) => typeof x === 'string' || x === undefined) as string[])),
          );
      matches.push(n);
    }
    applied.push({ id: row.id, matches });
  }
  return { code: out, applied };
};

/** Step 4: every row applied; the module graph holds only the pinned root's dist/prod/, each target loaded once. */
export const checkBuild = (root: string, moduleIds: readonly string[], loads: ReadonlyMap<string, number>, appliedIds: ReadonlySet<string>) => {
  const missing = ROWS.filter((r) => !appliedIds.has(r.id)).map((r) => r.id);
  if (missing.length > 0) throw new Error(`excalidraw-patch: rows not applied: ${missing.join(', ')}`);
  const prod = `${root}${sep}dist${sep}prod${sep}`;
  const marker = `@excalidraw${sep}excalidraw${sep}dist${sep}`;
  for (const id of moduleIds) {
    if (!id.includes(marker) && !id.includes('@excalidraw/excalidraw/dist/')) continue;
    if (id.startsWith('\0') || id.includes('?') || !id.startsWith(prod))
      throw new Error(`excalidraw-patch: module outside the pinned dist/prod/ or with a query: ${id}`);
  }
  for (const t of TARGETS) {
    const n = loads.get(join(root, t)) ?? 0;
    if (n !== 1) throw new Error(`excalidraw-patch: ${t} loaded ${n} time(s) by the plugin, expected 1`);
  }
};

/** Step 5: the output has no esm.sh and no CSS data: URL. */
export const checkOutput = (files: readonly { fileName: string; text: string }[]) => {
  for (const f of files) {
    if (!/\.(js|css)$/.test(f.fileName)) continue;
    if (f.text.includes('esm.sh')) throw new Error(`excalidraw-patch: esm.sh in ${f.fileName}`);
    if (f.fileName.endsWith('.css') && [...f.text.matchAll(CSS_DATA_URL)].length > 0)
      throw new Error(`excalidraw-patch: data: URL in ${f.fileName}`);
  }
};

/** The installed package's root (realpath), resolved the way the build resolves it. */
export const packageRoot = (from: string) => {
  const req = createRequire(join(from, 'package.json'));
  return realpathSync(dirname(dirname(dirname(req.resolve('@excalidraw/excalidraw')))));
};

export const excalidrawPatch = (): Plugin => {
  let root = '';
  let base = '/';
  const loads = new Map<string, number>();
  const appliedIds = new Set<string>();
  const manifest: { version: string; files: Record<string, string>; rows: { id: string; file: Target; matches: number[] }[]; assets: string[] } = {
    version: '', files: {}, rows: [], assets: [],
  };
  return {
    name: 'excalidraw-patch',
    apply: 'build',
    enforce: 'pre',
    configResolved(config) {
      base = config.base;
      root = packageRoot(config.root);
      const version = (JSON.parse(readFileSync(join(root, 'package.json'), 'utf8')) as { version: string }).version;
      if (version !== PINNED.version) throw new Error(`excalidraw-patch: @excalidraw/excalidraw ${version}, pinned ${PINNED.version}`);
      manifest.version = version;
    },
    load(id) {
      const path = id.split('?')[0] as string;
      const target = TARGETS.find((t) => path === join(root, t));
      if (target === undefined) return null;
      loads.set(path, (loads.get(path) ?? 0) + 1);
      const bytes = readFileSync(path);
      verifyPin(target, bytes);
      manifest.files[target] = sha256(bytes);
      const emitted = new Set<string>();
      const emit: Emit = (ext, data) => {
        const fileName = `assets/excalidraw-patch/${sha256(data).slice(0, 12)}.${ext}`;
        if (!emitted.has(fileName) && !manifest.assets.includes(fileName)) {
          this.emitFile({ type: 'asset', fileName, source: data });
          manifest.assets.push(fileName);
        }
        emitted.add(fileName);
        return `${base}${fileName}`;
      };
      const { code, applied } = applyRows(target, bytes.toString('utf8'), emit);
      for (const a of applied) {
        appliedIds.add(a.id);
        manifest.rows.push({ ...a, file: target });
      }
      return code;
    },
    buildEnd(error) {
      if (error) return;
      checkBuild(root, [...this.getModuleIds()], loads, appliedIds);
    },
    generateBundle(_options, bundle) {
      checkOutput(
        Object.values(bundle).map((f) => ({
          fileName: f.fileName,
          text: f.type === 'chunk' ? f.code : typeof f.source === 'string' ? f.source : Buffer.from(f.source).toString('utf8'),
        })),
      );
      this.emitFile({ type: 'asset', fileName: '.vite/excalidraw-patch.json', source: `${JSON.stringify(manifest, null, 2)}\n` });
    },
  };
};

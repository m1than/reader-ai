// @trace FR-UI-9 NFR-UI-1 FR-UI-11 NFR-NOTEBOOK-1 FR-UI-30 FR-UI-35 FR-GOAL-30 FR-UI-37 FR-UI-38
// One production build for the build checks, WEB-UI's initial-chunk budget and WEB-NOTEBOOK's editor-chunk budget
// (design pass review: shared build). `sourcemap: 'hidden'` writes maps without a sourceMappingURL comment, so the
// measured bytes are the served ones.
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { gzipSync } from 'node:zlib';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { bareStrings, matchesLiteral, sites, type Site } from './data-url-scan';
import { BARE_SCHEME_COMPARES, DATA_URL_SITES, type DataUrlRow } from './data-urls';
import { readYaml, webRoot } from './testing/fixtures';

let outDir = '';

beforeAll(async () => {
  outDir = mkdtempSync(join(tmpdir(), 'reader-web-build-'));
  const { build } = await import('vite');
  // Vitest sets NODE_ENV=test, which would make Vite bundle React's development build; measure the production build.
  const previous = process.env.NODE_ENV;
  process.env.NODE_ENV = 'production';
  try {
    await build({
      root: webRoot,
      configFile: `${webRoot}vite.config.ts`,
      mode: 'production',
      logLevel: 'silent',
      build: { outDir, emptyOutDir: true, sourcemap: 'hidden' },
    });
  } finally {
    process.env.NODE_ENV = previous;
  }
}, 180_000);

afterAll(() => rmSync(outDir, { recursive: true, force: true }));

const files = (dir: string): string[] =>
  readdirSync(dir, { withFileTypes: true }).flatMap((d) => (d.isDirectory() ? files(join(dir, d.name)) : [join(dir, d.name)]));

// WEB-UI FR-UI-9 (as revised): a build file with its text, the sources of its source map and whether index.html loads it.
interface Chunk {
  asset: string;
  text: string;
  sources: string[];
  initial: boolean;
}
const buildChunks = (): Chunk[] => {
  const initial = new Set(initialChunks());
  return files(outDir)
    .filter((f) => /\.(css|js|html)$/.test(f))
    .map((f) => {
      const asset = f.slice(outDir.length + 1);
      return { asset, text: readFileSync(f, 'utf8'), sources: sourcesOf(asset), initial: initial.has(asset) };
    });
};
const inPackage = (c: Chunk, pkg: string, file: string) => c.sources.some((s) => s.endsWith(`node_modules/${pkg}/${file}`));
// The rows a site belongs to: its literal matches and its file is the row's chunk (the stylesheet for a .css package file).
const ownersOf = (rows: readonly DataUrlRow[], c: Chunk, s: Site) =>
  rows.filter((r) => matchesLiteral(s, r.literal) && (r.file.endsWith('.css') ? c.asset.endsWith('.css') : c.asset.endsWith('.js') && inPackage(c, r.package, r.file)));
const siteFindings = (rows: readonly DataUrlRow[], chunks: Chunk[]): string[] => {
  const found: string[] = [];
  const counts = new Map<string, number>();
  for (const c of chunks)
    for (const s of sites(c.text)) {
      const own = ownersOf(rows, c, s);
      if (own.length !== 1) {
        found.push(`${own.length === 0 ? 'site outside the rows' : 'site in two rows'}: ${c.asset} ${s.text.slice(0, 40)}`);
        continue;
      }
      counts.set(own[0]!.id, (counts.get(own[0]!.id) ?? 0) + 1);
      if (c.initial && !own[0]!.file.endsWith('.css')) found.push(`row ${own[0]!.id} site in an initial chunk: ${c.asset}`);
    }
  for (const r of rows) {
    const n = counts.get(r.id) ?? 0;
    if (n === 0) found.push(`row ${r.id} has no site`);
    else if (n !== r.buildSites) found.push(`row ${r.id}: ${n} sites, pinned ${r.buildSites}`);
  }
  return found;
};
const installed = (pkg: string) => JSON.parse(readFileSync(`${webRoot}node_modules/${pkg}/package.json`, 'utf8')) as { version: string };
const pinFindings = (rows: readonly DataUrlRow[]): string[] => {
  const found: string[] = [];
  for (const r of rows) {
    if (installed(r.package).version !== r.version) found.push(`${r.package}: installed ${installed(r.package).version}, pinned ${r.version}`);
    const n = sites(readFileSync(`${webRoot}node_modules/${r.package}/${r.file}`, 'utf8')).filter((s) => matchesLiteral(s, r.literal)).length;
    if (n !== r.fileSites) found.push(`${r.package}: ${n} sites in ${r.file}, pinned ${r.fileSites}`);
    if (r.lock !== undefined) {
      const entry = (JSON.parse(readFileSync(`${webRoot}package-lock.json`, 'utf8')) as { packages: Record<string, { resolved?: string; integrity?: string }> }).packages[`node_modules/${r.package}`];
      if (entry?.resolved !== r.lock.resolved || entry?.integrity !== r.lock.integrity) found.push(`${r.package}: lockfile entry differs from the pinned tarball`);
    }
  }
  for (const b of BARE_SCHEME_COMPARES) if (installed(b.package).version !== b.version) found.push(`${b.package}: installed ${installed(b.package).version}, pinned ${b.version}`);
  return found;
};
const bareFindings = (chunks: Chunk[]): string[] => {
  const found: string[] = [];
  const total = chunks.reduce((n, c) => n + bareStrings(c.text), 0);
  if (total !== BARE_SCHEME_COMPARES.length) found.push(`${total} bare data: strings, pinned ${BARE_SCHEME_COMPARES.length}`);
  for (const b of BARE_SCHEME_COMPARES) {
    const n = chunks.filter((c) => inPackage(c, b.package, b.file)).reduce((m, c) => m + bareStrings(c.text), 0);
    if (n !== 1) found.push(`${b.package}: ${n} bare strings in its chunk, pinned 1`);
  }
  return found;
};

describe('build (FR-UI-9)', () => {
  it('emits fonts and images as files and inlines no data: URL outside the DATA_URL_SITES rows', () => {
    expect(files(outDir).some((f) => /\.woff2$/.test(f))).toBe(true);
    expect(DATA_URL_SITES).toHaveLength(12);
    expect(DATA_URL_SITES.reduce((n, r) => n + r.buildSites, 0)).toBe(13);
    // every site maps to exactly one row, per-row counts, no row without a site, no site of a lazy row in an initial chunk
    expect(siteFindings(DATA_URL_SITES, buildChunks())).toEqual([]);
    // each row's package: the installed version and the sites in its package file
    expect(pinFindings(DATA_URL_SITES)).toEqual([]);
  });

  it('holds exactly 2 bare data: scheme compares, in the dompurify and cytoscape chunks', () => {
    expect(bareFindings(buildChunks())).toEqual([]);
    expect(BARE_SCHEME_COMPARES.map((b) => [b.package, b.version])).toEqual([['dompurify', '3.5.1'], ['cytoscape', '3.35.0']]);
  });

  // The scans' own oracle (WEB-UI FR-UI-9): a fixture with one site of each scan kind and the shapes that are none.
  it('finds exactly the sites of a fixture, and the bare strings of scan D', () => {
    const fixture = [
      'a{mask:url("data:image/svg+xml,%3Csvg")}', // A
      'x="data:text/plain;base64,AA"', // B
      'y=`data:${t};base64`', // C
      "b{background:url( \n 'data:image/png,x')}", // A, whitespace-split
      'ok=u.startsWith("data:")', // a bare scheme compare: no site
      'const mydata:image/png = 1', // `data:` inside an identifier: no site
    ].join('\n');
    expect(sites(fixture).map((s) => s.at)).toEqual(
      ['data:image/svg+xml,%3Csvg', 'data:text/plain;base64,AA', 'data:${t};base64', 'data:image/png,x'].map((t) => fixture.indexOf(t)),
    );
    expect(sites(fixture).map((s) => s.text.slice(0, 14))).toEqual(['data:image/svg', 'data:text/plai', 'data:${t};base', 'data:image/png']);
    expect([`'data:'`, '"data:"', '`data:`'].map(bareStrings)).toEqual([1, 1, 1]);
    expect(bareStrings(`'data:"`)).toBe(0);
    expect(bareStrings(fixture)).toBe(1);
  });

  it('finds a data URL with no MIME type and one in capitals', () => {
    const fixture = ['a="data:,hello"', "b='data:;base64,AA'", 'c="DATA:image/png;base64,AA"', 'd=url(Data:text/plain,x)', 'e=`data:`'].join('\n');
    expect(sites(fixture).map((s) => s.text.slice(0, 11))).toEqual(['data:,hello', 'data:;base6', 'DATA:image/', 'Data:text/p']);
    expect(bareStrings('x="DATA:"')).toBe(1);
  });

  // Tampers that must fail: a change of the table or of a chunk is found by its own check.
  it('fails each tamper of the table or of a chunk', () => {
    const chunks = buildChunks();
    const rows = [...DATA_URL_SITES];
    const raised = rows.map((r, i) => (i === 3 ? { ...r, buildSites: r.buildSites + 1 } : r));
    expect(siteFindings(raised, chunks).join('\n')).toContain(`row ${rows[3]!.id}: 1 sites, pinned 2`);
    expect(siteFindings(rows.filter((_, i) => i !== 5), chunks).join('\n')).toContain('site outside the rows');
    expect(pinFindings(rows.map((r, i) => (i === 7 ? { ...r, version: '0.0.1' } : r))).join('\n')).toContain(`${rows[7]!.package}: installed`);
    expect(pinFindings(rows.map((r, i) => (i === 11 ? { ...r, fileSites: 6 } : r))).join('\n')).toContain('sites in dist/prod/chunk-K2UTITRG.js');
    expect(pinFindings(rows.map((r, i) => (i === 0 ? { ...r, lock: { ...r.lock!, integrity: 'sha512-x' } } : r))).join('\n')).toContain('lockfile entry differs');
    const initial = chunks.find((c) => c.initial && c.asset.endsWith('.js'))!;
    const injected = (c: Chunk, extra: string, sources: string[] = c.sources) => chunks.map((x) => (x === c ? { ...c, text: `${c.text};${extra}`, sources } : x));
    expect(siteFindings(rows, injected(initial, 'var u="data:image/png;base64,AAAA"')).join('\n')).toContain(`site outside the rows: ${initial.asset}`);
    for (const shape of ['var u="data:,hello"', 'var u="data:;base64,AAAA"', 'var u="DATA:image/png;base64,AAAA"']) expect(siteFindings(rows, injected(initial, shape)).join('\n')).toContain(`site outside the rows: ${initial.asset}`);
    // a literal of a lazy row in an initial chunk whose map lists that row's package
    expect(siteFindings(rows, injected(initial, 'var u="data:font/woff2;base64,AAAA"', [...initial.sources, 'x/node_modules/@excalidraw/excalidraw/dist/prod/chunk-EIO257PC.js'])).join('\n')).toContain(
      `row ${rows[5]!.id} site in an initial chunk`,
    );
    const dompurify = chunks.find((c) => c.sources.some((s) => s.endsWith('node_modules/dompurify/dist/purify.es.mjs')))!;
    expect(bareFindings(injected(dompurify, `var s="data:"`)).join('\n')).toContain('3 bare data: strings, pinned 2');
  });

  it('keeps markdown, math, highlighting and the lesson view out of the initial chunks', () => {
    const html = readFileSync(join(outDir, 'index.html'), 'utf8');
    const initial = [...html.matchAll(/(?:src|href)="\/(assets\/[^"]+\.js)"/g)].map((m) => readFileSync(join(outDir, m[1]!), 'utf8'));
    expect(initial.length).toBeGreaterThan(0);
    const joined = initial.join('\n');
    expect(joined).not.toMatch(/katex|KaTeX/);
    expect(joined).not.toMatch(/createHighlighterCore|shiki/);
  });

  // WEB-UI FR-UI-30 as revised (WEB-SESSION): the home is lazy; its catalogue text stays out of the initial chunks.
  it('keeps the study session (the home, its step labels) out of the initial chunks', () => {
    const html = readFileSync(join(outDir, 'index.html'), 'utf8');
    const initial = [...html.matchAll(/(?:src|href)="\/(assets\/[^"]+\.js)"/g)].map((m) => readFileSync(join(outDir, m[1]!), 'utf8'));
    expect(initial.join('\n')).not.toContain('two-minute version');
  });

  it('copies theme.js from src/public to the build root, where index.html loads it (FR-UI-16, code review B1)', () => {
    expect(existsSync(join(outDir, 'theme.js'))).toBe(true);
    expect(readFileSync(join(outDir, 'theme.js'), 'utf8')).toContain("localStorage.getItem('reader-ai.theme')");
    expect(readFileSync(join(outDir, 'index.html'), 'utf8')).toMatch(/<head>[\s\S]*<script src="\/theme\.js"><\/script>[\s\S]*<\/head>/);
  });
});

describe('bundle budget (NFR-UI-1)', () => {
  it('initial JavaScript of the lesson-list route stays within the spec threshold', () => {
    const spec = readYaml<{ nfr: Array<{ id: string; threshold: number }> }>('spec/modules/WEB-UI.yaml');
    const threshold = spec.nfr.find((n) => n.id === 'NFR-UI-1')?.threshold ?? 0;
    const html = readFileSync(join(outDir, 'index.html'), 'utf8');
    const initial = [...html.matchAll(/(?:src|href)="\/(assets\/[^"]+\.js)"/g)].map((m) => m[1]!);
    const size = initial.reduce((sum, f) => sum + gzipSync(readFileSync(join(outDir, f)), { level: 9 }).length, 0);
    console.info(`NFR-UI-1 initial JS gzip ${size} B over ${initial.length} chunks`);
    expect(threshold).toBeGreaterThan(0);
    expect(size).toBeLessThanOrEqual(threshold);
  });
});

// Every chunk's sources, from its hidden source map.
const sourcesOf = (asset: string): string[] => {
  const map = join(outDir, `${asset}.map`);
  return existsSync(map) ? (JSON.parse(readFileSync(map, 'utf8')) as { sources: string[] }).sources : [];
};
const initialChunks = () => {
  const html = readFileSync(join(outDir, 'index.html'), 'utf8');
  return [...html.matchAll(/(?:src|href)="\/(assets\/[^"]+\.js)"/g)].map((m) => m[1]!);
};

describe('lazy menu, drawer and icons (FR-UI-11, design pass review B1)', () => {
  it('keeps the library menu, drawer and icon entries, and CodeMirror, out of the initial chunks', () => {
    const initial = initialChunks();
    expect(initial.length).toBeGreaterThan(0);
    const sources = initial.flatMap(sourcesOf);
    expect(sources.length).toBeGreaterThan(10);
    expect(sources.filter((s) => /@acme\/ui\/dist\/esm\/(menu|drawer|icon)\.js$/.test(s))).toEqual([]);
    expect(sources.filter((s) => /node_modules\/@(codemirror|lezer)\//.test(s))).toEqual([]);
  });
});

describe('lazy Russian catalogues and management layer (FR-UI-30)', () => {
  it('lists no messages.ru module and no web/src/manage module other than the slot stubs in an initial chunk', () => {
    const initial = initialChunks();
    const sources = initial.flatMap(sourcesOf);
    expect(sources.length).toBeGreaterThan(10);
    expect(sources.filter((s) => /messages\.ru\.ts$/.test(s))).toEqual([]);
    expect(sources.filter((s) => /src\/manage\//.test(s) && !/src\/manage\/slot\.tsx$/.test(s))).toEqual([]);
    // FR-UI-35 / SRV-GOAL FR-GOAL-30: no goal module in an initial chunk.
    expect(sources.filter((s) => /src\/goal\//.test(s))).toEqual([]);
    // WEB-AUTHORING FR-AUTHORING-1 (paired WEB-UI FR-UI-38): the owner's review screens are lazy chunks too.
    expect(sources.filter((s) => /src\/authoring\//.test(s))).toEqual([]);
    // The English catalogue of the shell is static; the Russian one exists, in a lazy chunk.
    expect(sources.some((s) => /src\/app\/messages\.en\.ts$/.test(s))).toBe(true);
    const assets = readdirSync(join(outDir, 'assets')).filter((f) => f.endsWith('.js')).map((f) => `assets/${f}`);
    expect(assets.some((a) => sourcesOf(a).some((s) => /src\/app\/messages\.ru\.ts$/.test(s)))).toBe(true);
  });
});

describe('knowledge pages stay lazy (FR-UI-37 [build])', () => {
  it('lists no web/src/kb module in an initial chunk, and records the initial size beside the last record', () => {
    const initial = initialChunks();
    const sources = initial.flatMap(sourcesOf);
    expect(sources.length).toBeGreaterThan(10);
    expect(sources.filter((s) => /src\/kb\//.test(s))).toEqual([]);
    const spec = readYaml<{ nfr: Array<{ id: string; threshold: number }> }>('spec/modules/WEB-UI.yaml');
    const threshold = spec.nfr.find((n) => n.id === 'NFR-UI-1')?.threshold ?? 0;
    const size = initial.reduce((sum, f) => sum + gzipSync(readFileSync(join(outDir, f)), { level: 9 }).length, 0);
    console.info(`WEB-KB B3 initial JS gzip ${size} B (FR-UI-37 record; NFR-UI-1 threshold ${threshold})`);
    expect(size).toBeLessThanOrEqual(threshold);
  });
});

describe('editor chunk budget (NFR-NOTEBOOK-1)', () => {
  it('puts CodeMirror in lazy chunks only, within the spec threshold', () => {
    const spec = readYaml<{ nfr: Array<{ id: string; threshold: number }> }>('spec/modules/WEB-NOTEBOOK.yaml');
    const threshold = spec.nfr.find((n) => n.id === 'NFR-NOTEBOOK-1')?.threshold ?? 0;
    const assets = readdirSync(join(outDir, 'assets')).filter((f) => f.endsWith('.js')).map((f) => `assets/${f}`);
    const chunks = assets.filter((a) => sourcesOf(a).some((s) => /node_modules\/@(codemirror|lezer)\//.test(s)));
    expect(chunks.length).toBeGreaterThan(0);
    const initial = new Set(initialChunks());
    for (const c of chunks) expect(initial.has(c), c).toBe(false);
    const size = chunks.reduce((sum, f) => sum + gzipSync(readFileSync(join(outDir, f)), { level: 9 }).length, 0);
    console.info(`NFR-NOTEBOOK-1 editor chunks gzip ${size} B over ${chunks.length} chunks`);
    expect(threshold).toBe(137768);
    expect(size).toBeLessThanOrEqual(threshold);
  });
});

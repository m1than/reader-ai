// The data: URL sites the production build may hold (WEB-UI FR-UI-9 as revised, `data_url_revision`; ADR-0047,
// ADR-0013). Data for web/src/app/build.test.ts and for WEB-DIAGRAM FR-DIAGRAM-14's request oracle; no shipped module
// imports it. Each site is accepted by evidence (its path is unreachable in the product): the evidence per row is in
// the spec's `literals`. A new literal, a new version of a row's package or a moved site fails the build test until a
// reviewed spec change adds or changes its row.

export interface DataUrlRow {
  id: string;
  /** The fixed text from `data:` (whitespace removed, quotes read as `"`) that a site of this row starts with. */
  literal: string;
  package: string;
  /** The installed version, read from the package's package.json and pinned. */
  version: string;
  /** The package file that carries the literal, relative to the package. A `.css` file lands in the app stylesheet. */
  file: string;
  /** Sites in `file` found by the same scans and the same literal match. */
  fileSites: number;
  /** Sites in the production build (all rows: 13). */
  buildSites: number;
  /** The package's package-lock.json entry, when its package.json does not tell the release (the vendored tarball). */
  lock?: { resolved: string; integrity: string };
}

// Row 1's version is the installed package.json's "0.0.0": the vendored tarball (web/vendor/acme-ui-v0.1.0.tgz, release
// v0.1.0) does not stamp its release in package.json, so a new release is caught by the pinned lockfile entry (`lock`:
// the tarball's resolved path and sha512 integrity) and by the pinned site counts.
export const DATA_URL_SITES: readonly DataUrlRow[] = [
  { id: 'library-sort-mask', literal: 'data:image/svg+xml,%3Csvg', package: '@acme/ui', version: '0.0.0', file: 'dist/styles.css', fileSites: 1, buildSites: 2, lock: { resolved: 'file:vendor/acme-ui-v0.1.0.tgz', integrity: 'sha512-oKw8/cgBLoTm8LXQ5Q7VkfNqXAgkLDZU21SAUgkdFNmFuoKhFMNPdhktFY/kA1DqaoNa7GbLAxDdE/9GQ6FXHg==' } },
  { id: 'codemirror-highlight-tab', literal: 'data:image/svg+xml,<svg', package: '@codemirror/view', version: '6.43.15', file: 'dist/index.js', fileSites: 1, buildSites: 1 },
  { id: 'mermaid-config-sanitizer', literal: 'data:"', package: 'mermaid', version: '11.17.2', file: 'dist/chunks/mermaid.core/chunk-DU6HZSFF.mjs', fileSites: 1, buildSites: 1 },
  { id: 'mermaid-to-excalidraw-graph-image', literal: 'data:image/svg+xml;base64,', package: '@excalidraw/mermaid-to-excalidraw', version: '2.2.2', file: 'dist/parseMermaid.js', fileSites: 1, buildSites: 1 },
  { id: 'mermaid-sandbox-iframe', literal: 'data:text/html;charset=UTF-8;base64,', package: 'mermaid', version: '11.17.2', file: 'dist/mermaid.core.mjs', fileSites: 1, buildSites: 1 },
  { id: 'excalidraw-subset-woff2', literal: 'data:font/woff2;base64,', package: '@excalidraw/excalidraw', version: '0.18.1', file: 'dist/prod/chunk-EIO257PC.js', fileSites: 1, buildSites: 1 },
  { id: 'excalidraw-subset-wasm-prefix', literal: 'data:application/octet-stream;base64,', package: '@excalidraw/excalidraw', version: '0.18.1', file: 'dist/prod/chunk-EIO257PC.js', fileSites: 1, buildSites: 1 },
  { id: 'pica-cib-region-probe', literal: 'data:image/jpeg;base64,', package: 'pica', version: '7.1.1', file: 'dist/pica.js', fileSites: 1, buildSites: 1 },
  { id: 'pica-offscreen-worker-probe', literal: 'data:text/javascript;base64,', package: 'pica', version: '7.1.1', file: 'dist/pica.js', fileSites: 1, buildSites: 1 },
  { id: 'image-blob-reduce-cib-region-probe', literal: 'data:image/jpeg;base64,', package: 'image-blob-reduce', version: '3.0.1', file: 'dist/image-blob-reduce.esm.mjs', fileSites: 1, buildSites: 1 },
  { id: 'image-blob-reduce-offscreen-worker-probe', literal: 'data:text/javascript;base64,', package: 'image-blob-reduce', version: '3.0.1', file: 'dist/image-blob-reduce.esm.mjs', fileSites: 1, buildSites: 1 },
  { id: 'excalidraw-file-data-url', literal: 'data:${', package: '@excalidraw/excalidraw', version: '0.18.1', file: 'dist/prod/chunk-K2UTITRG.js', fileSites: 7, buildSites: 1 },
];

/** Scan (D): bare `data:` strings are scheme compares; exactly one in the chunk of each package file below. */
export const BARE_SCHEME_COMPARES: readonly { package: string; version: string; file: string }[] = [
  { package: 'dompurify', version: '3.5.1', file: 'dist/purify.es.mjs' },
  { package: 'cytoscape', version: '3.35.0', file: 'dist/cytoscape.esm.mjs' },
];

/** Rows 3 to 11 (index 2 to 10): their sites sit in lazy chunks no diagram page requests (FR-DIAGRAM-14). */
export const UNREQUESTED_ROWS: readonly DataUrlRow[] = DATA_URL_SITES.slice(2, 11);

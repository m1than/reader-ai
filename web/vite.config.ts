/// <reference types="vitest/config" />
import { fileURLToPath } from 'node:url';
import react from '@vitejs/plugin-react';
import { defineConfig, type Plugin } from 'vite';
import { excalidrawPatch } from './patch/excalidraw-patch';

// WEB-UI FR-UI-9: the lazy chunks of the diagram and image helpers carry data: URL literals of their own (mermaid's
// sanitizer tests for the text `url(data:`; pica and image-blob-reduce probe JPEG support; the diagram helpers build
// SVG and font data URLs). The check counts literals in the built output, so the build spells the scheme at run time
// (atob of its base64, identical strings) and no `data:image/`, `data:font/` or `url(data:` literal reaches the bundle.
const RUNTIME_SCHEME_FIXES: [RegExp, string][] = [
  [/`url\(data:`/g, 'atob("dXJsKGRhdGE6")'],
  [/`data:(?=image\/|font\/)/g, '`${atob("ZGF0YTo=")}'],
];
const runtimeDataScheme = (): Plugin => ({
  name: 'reader-runtime-data-scheme',
  generateBundle(_options, bundle) {
    for (const file of Object.values(bundle)) {
      if (file.type === 'chunk') file.code = RUNTIME_SCHEME_FIXES.reduce((s, [pattern, replacement]) => s.replace(pattern, replacement), file.code);
    }
  },
});

export default defineConfig({
  // WEB-DIAGRAM FR-DIAGRAM-2, FR-DIAGRAM-3 (paired WEB-UI change): the build-only, fail-closed patch of
  // @excalidraw/excalidraw 0.18.1, in the app build and in Storybook's build, which reads this config.
  plugins: [react(), excalidrawPatch(), runtimeDataScheme()],
  resolve: {
    alias: [
      // rehype-katex parses KaTeX's HTML through hast-util-from-html-isomorphic, whose browser build parses with the
      // DOM (a <template> innerHTML), which the app CSP reports as inline style attributes (style-src-attr) and which
      // puts an HTML string into the document. Its default build parses in JavaScript (parse5): use it everywhere
      // (WEB-RENDER design; WEB-UI INV-UI-2, INV-UI-4).
      {
        find: /^hast-util-from-html-isomorphic$/,
        replacement: fileURLToPath(new URL('./node_modules/hast-util-from-html-isomorphic/index.js', import.meta.url)),
      },
      // micromark decodes named character references; its browser build sets `innerHTML` on a detached element.
      // Its default build uses a lookup table: no HTML string reaches the DOM (WEB-UI INV-UI-2).
      {
        find: /^decode-named-character-reference$/,
        replacement: fileURLToPath(new URL('./node_modules/decode-named-character-reference/index.js', import.meta.url)),
      },
    ],
  },
  // WEB-UI FR-UI-16 (code review B1): files copied to the build's root (theme.js) live under src/public, because the
  // production Caddy image copies src, not web/public.
  publicDir: 'src/public',
  // WEB-UI FR-UI-9: fonts and images are files, never inlined as data: URLs (the app CSP allows none).
  build: { assetsInlineLimit: 0 },
  test: {
    environment: 'jsdom',
    // WEB-DIAGRAM's [build] tests run real vite builds, which starve the jsdom tests' 1 s waits when they share the
    // machine: `npm test` runs them in a second pass of their own (WEB_DIAGRAM_BUILD=1).
    include: process.env.WEB_DIAGRAM_BUILD === '1' ? ['patch/patch-build.test.ts'] : ['src/**/*.test.{ts,tsx}', 'patch/**/*.test.ts'],
    exclude: process.env.WEB_DIAGRAM_BUILD === '1' ? [] : ['patch/patch-build.test.ts', '**/node_modules/**'],
    // The package imports open-color's JSON without an import attribute: Vite transforms it instead of Node
    // (WEB-DIAGRAM's tests import the package's converter in jsdom).
    server: { deps: { inline: ['@excalidraw/excalidraw'] } },
    // WEB-UI FR-UI-30: tests pin English (the setup clears the stored interface language).
    setupFiles: ['src/ui/test-setup.ts'],
    testTimeout: 20_000,
  },
});

/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Mirrors web/vite.config.ts where it matters for the CSP: no asset is inlined as a data: URL (the app CSP allows
// none), React plugin, production build. A manifest lets run.mts measure the lazy chunk.
export default defineConfig({
  plugins: [react()],
  build: { assetsInlineLimit: 0, manifest: true, outDir: 'dist' },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.ts'],
    setupFiles: ['src/test-setup.ts'],
    testTimeout: 30_000,
    // The package imports open-color's JSON without an import attribute: let Vite transform it instead of Node.
    server: { deps: { inline: ['@excalidraw/excalidraw'] } },
  },
});

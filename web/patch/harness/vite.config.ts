// WEB-DIAGRAM harness build (`npm run build-diagram`): the app's React plugin, `assetsInlineLimit: 0` (no data: URLs,
// WEB-UI FR-UI-9) and the build-only patch plugin, at base /__diagram__/ (served there by WEB-UI's test server).
import { fileURLToPath } from 'node:url';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import { excalidrawPatch } from '../excalidraw-patch';

export const harnessRoot = fileURLToPath(new URL('.', import.meta.url));

export default defineConfig({
  root: harnessRoot,
  base: '/__diagram__/',
  publicDir: false,
  plugins: [react(), excalidrawPatch()],
  build: { outDir: 'dist', emptyOutDir: true, assetsInlineLimit: 0 },
});

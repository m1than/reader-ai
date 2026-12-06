// WEB-DIAGRAM FR-DIAGRAM-1, FR-DIAGRAM-11: module code run before Canvas.tsx is imported. It sets the package's asset
// path to an absolute URL built from the build's base and the document (the package resolves a path that starts with
// `./` or `/` against the origin, not the document: `normalizeBaseUrl` in dist/prod/), so the app (base `/`), the
// harness (`/__diagram__/`) and Storybook (`./` under `/storybook/`) each request their own emitted fonts; and it
// registers the window capture listeners before the package registers any.
import { installGuards } from './keys';

declare global {
  interface Window {
    EXCALIDRAW_ASSET_PATH?: string | string[];
  }
}

export const assetPath = (base: string, baseURI: string): string => new URL(`${base}assets/excalidraw/`, baseURI).href;

if (typeof window !== 'undefined') {
  window.EXCALIDRAW_ASSET_PATH = assetPath(import.meta.env.BASE_URL, document.baseURI);
  installGuards(window);
}

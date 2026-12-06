// @trace FR-DIAGRAM-1
// The package and its loading: exactly 0.18.1 in package.json and the lockfile; a runtime import of the package only
// in Canvas.tsx (other shipped modules `import type` only); Canvas.tsx imported only dynamically.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { describe, expect, it } from 'vitest';

const web = join(import.meta.dirname, '..', '..');
const walk = (dir: string): string[] =>
  readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
const shipped = () =>
  walk(join(web, 'src'))
    .filter((f) => /\.(ts|tsx)$/.test(f) && !/\.test\.tsx?$|\.stories\.tsx$/.test(f) && !/\/diagram\/testing[^/]*$/.test(f))
    .map((f) => ({ file: relative(web, f), text: readFileSync(f, 'utf8') }));

describe('the pin (FR-DIAGRAM-1)', () => {
  it('names exactly 0.18.1 in package.json and the lockfile', () => {
    const pkg = JSON.parse(readFileSync(join(web, 'package.json'), 'utf8')) as { dependencies: Record<string, string> };
    expect(pkg.dependencies['@excalidraw/excalidraw']).toBe('0.18.1');
    const lock = JSON.parse(readFileSync(join(web, 'package-lock.json'), 'utf8')) as { packages: Record<string, { version?: string; dependencies?: Record<string, string> }> };
    expect(lock.packages['']?.dependencies?.['@excalidraw/excalidraw']).toBe('0.18.1');
    expect(lock.packages['node_modules/@excalidraw/excalidraw']?.version).toBe('0.18.1');
  });
});

describe('loading (FR-DIAGRAM-1)', () => {
  it('only Canvas.tsx imports the runtime; others use import type', () => {
    const runtime = /^\s*import\s+(?!type\b)[^;]*?from\s+['"]@excalidraw\/excalidraw(\/[^'"]*)?['"]|^\s*import\s+['"]@excalidraw\/excalidraw[^'"]*['"]/gm;
    const importers = shipped().filter((f) => [...f.text.matchAll(runtime)].length > 0).map((f) => f.file);
    expect(importers).toEqual(['src/diagram/Canvas.tsx']);
    expect(shipped().filter((f) => /import\(\s*['"]@excalidraw/.test(f.text))).toEqual([]);
  });

  it('imports Canvas.tsx only dynamically', () => {
    const staticCanvas = /^\s*import\s+(?!type\b)[^;]*from\s+['"]\.\/Canvas['"]/m;
    expect(shipped().filter((f) => staticCanvas.test(f.text)).map((f) => f.file)).toEqual([]);
    expect(readFileSync(join(web, 'src/diagram/parts.tsx'), 'utf8')).toMatch(/import\('\.\/Canvas'\)/);
  });

  it('sets the asset path in module code imported ahead of the lazy canvas, never in an inline script', async () => {
    const parts = readFileSync(join(web, 'src/diagram/parts.tsx'), 'utf8');
    expect(parts.indexOf("import './asset-path'")).toBeLessThan(parts.indexOf("import('./Canvas')"));
    expect(readFileSync(join(web, 'index.html'), 'utf8')).not.toMatch(/EXCALIDRAW_ASSET_PATH/);
    const { assetPath } = await import('./asset-path');
    expect(assetPath('/', 'http://localhost/lessons/w01')).toBe('http://localhost/assets/excalidraw/');
    expect(assetPath('./', 'http://127.0.0.1:4173/storybook/iframe.html?id=x')).toBe('http://127.0.0.1:4173/storybook/assets/excalidraw/');
    expect(assetPath('/__diagram__/', 'http://127.0.0.1:4173/__diagram__/?case=all')).toBe('http://127.0.0.1:4173/__diagram__/assets/excalidraw/');
    expect(window.EXCALIDRAW_ASSET_PATH).toBe(new URL('/assets/excalidraw/', document.baseURI).href);
  });
});

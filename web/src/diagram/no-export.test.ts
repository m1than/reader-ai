// @trace FR-DIAGRAM-15
// Never SVG: no module under web/src/diagram imports exportToSvg, exportToBlob or exportToCanvas, or creates a Blob or
// an object URL.
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

describe('no export (FR-DIAGRAM-15)', () => {
  it('scans every source of web/src/diagram', () => {
    const dir = import.meta.dirname;
    const files = readdirSync(dir).filter((f) => /\.(ts|tsx)$/.test(f) && !/\.test\.tsx?$/.test(f));
    expect(files.length).toBeGreaterThan(8);
    for (const f of files) {
      const text = readFileSync(join(dir, f), 'utf8');
      expect(text, f).not.toMatch(/exportToSvg|exportToBlob|exportToCanvas|new Blob\b|createObjectURL|image\/svg\+xml/);
    }
  });
});

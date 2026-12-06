// WEB-DIAGRAM test support (imported by tests only, first, before the package): jsdom has no canvas and no FontFace.
// The package probes a 2D context at import and measures text through one; a fixed stub (8 px per character) keeps
// the conversion deterministic. Also the fixtures VEC-DIAGRAM-1..4.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';
import { parse } from 'yaml';
import type { DiagramSpec } from './spec';

// Vitest runs without globals here, so Testing Library does not unmount between tests by itself.
afterEach(() => cleanup());

const stub = {
  filter: 'none',
  font: '',
  measureText: (t: string) => ({ width: [...t].length * 8, actualBoundingBoxAscent: 10, actualBoundingBoxDescent: 3 }),
};
if (typeof HTMLCanvasElement !== 'undefined')
  HTMLCanvasElement.prototype.getContext = (() => stub) as unknown as typeof HTMLCanvasElement.prototype.getContext;

class StubFontFace {
  family: string;
  status = 'loaded';
  constructor(family: string) {
    this.family = family;
  }
  load(): Promise<this> {
    return Promise.resolve(this);
  }
}
const g = globalThis as unknown as { FontFace?: unknown; document?: Document };
if (g.FontFace === undefined) g.FontFace = StubFontFace;
if (typeof document !== 'undefined' && !('fonts' in document))
  Object.defineProperty(document, 'fonts', {
    value: { add: () => undefined, has: () => false, check: () => true, load: () => Promise.resolve([]), ready: Promise.resolve(), [Symbol.iterator]: [][Symbol.iterator] },
  });

const repo = join(import.meta.dirname, '..', '..', '..');
const fixture = (name: string) => readFileSync(join(repo, 'spec/fixtures/WEB-DIAGRAM', name), 'utf8');

export interface InvalidCase { name: string; reason: string; spec: unknown }
export const SPECS = JSON.parse(fixture('specs.json')) as { valid: Record<string, DiagramSpec>; invalid: InvalidCase[] };
export const SCENES = JSON.parse(fixture('scenes.json')) as { cases: { name: string; codes: string[]; scene: unknown; generate?: string }[] };
export const GRAPH = parse(fixture('graph.yaml')) as {
  graph: { nodes: string[]; cases: { name: string; key: [string, string][]; response?: [string, string][]; generate?: string; outcome?: string; missing?: number; reversed?: number; extra?: number; refused?: string }[] };
  drawn: { name: string; hidden: [string, string, string][]; drawn: [string, string][]; missing: number; reversed: number; extra: number }[];
};
export const LESSON = JSON.parse(fixture('lesson.json')) as { _roles: Record<string, string>; metadata: { reader: { diagrams: DiagramSpec[] } } };
export const spec = (name: string): DiagramSpec => SPECS.valid[name] as DiagramSpec;

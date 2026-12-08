// @trace FR-SESSION-1 INV-SESSION-3
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

// Red: the static scan of INV-SESSION-3. Vitest runs with web/ as the working directory.
// The routes of FR-SESSION-1 (and WEB-UI's `/api/me`) are the only /api/ prefixes the module may name, and only in api.ts.
const ALLOWED_PREFIXES = [
  '/api/learner/sessions', '/api/learner/events', '/api/learner/state', '/api/learner/routes', '/api/learner/diagnoses',
  '/api/habit/plan', '/api/habit/tracker', '/api/habit/metrics', '/api/habit/intention', '/api/habit/entries',
  '/api/recall/due', '/api/recall/cards', '/api/lessons', '/api/me',
];

const sources = (dir: string): string[] =>
  readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
  });

describe('session route surface (INV-SESSION-3)', () => {
  it('writes /api/ paths only in api.ts, and only the routes of FR-SESSION-1', () => {
    const literals = sources(join(process.cwd(), 'src/session')).flatMap((file) =>
      [...readFileSync(file, 'utf8').matchAll(/['"`](\/api\/[^'"`\s]*)/g)].map((m) => ({ file, path: m[1]! })),
    );
    expect(literals.filter((l) => !l.file.endsWith('/api.ts'))).toEqual([]);
    expect(literals.filter((l) => !ALLOWED_PREFIXES.some((p) => l.path === p || l.path.startsWith(`${p}/`) || l.path.startsWith(`${p}?`)))).toEqual([]);
  });
});

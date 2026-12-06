// @vitest-environment node
// @trace INV-DIAGRAM-3
// The patch fails closed: every generated single-byte change in a pinned target fails the pin, and every change of a
// row's anchor that alters its match count fails the row, before any output is written.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { type Emit, type PatchError, ROWS, TARGETS, applyRows, packageRoot, verifyPin } from './excalidraw-patch';

const root = packageRoot(join(import.meta.dirname, '..'));
const bytes = Object.fromEntries(TARGETS.map((t) => [t, readFileSync(join(root, t))]));
const emit: Emit = (ext) => `/x.${ext}`;
const codeOf = (fn: () => unknown) => {
  try {
    fn();
    return null;
  } catch (e) {
    return (e as PatchError).code;
  }
};

describe('INV-DIAGRAM-3', () => {
  it('every single-byte change of a target fails the pin', () => {
    fc.assert(
      fc.property(fc.constantFrom(...TARGETS), fc.double({ min: 0, max: 1, noNaN: true, maxExcluded: true }), fc.integer({ min: 1, max: 255 }), (t, at, x) => {
        const b = Buffer.from(bytes[t] as Buffer);
        const i = Math.floor(at * b.length);
        b[i] = (b[i] as number) ^ x;
        expect(codeOf(() => verifyPin(t, b))).toBe('patch_sha256');
      }),
      { numRuns: 60 },
    );
  });

  it('every anchor change that alters a match count fails the row', () => {
    const anchors = ROWS.flatMap((r) => r.edits.map((e, i) => ({ row: r, e, i })));
    fc.assert(
      fc.property(fc.constantFrom(...anchors), fc.integer({ min: 0, max: 400 }), fc.constantFrom('drop', 'duplicate'), ({ row, e }, offset, how) => {
        const original = (bytes[row.file] as Buffer).toString('utf8');
        const matches = typeof e.find === 'string' ? [{ index: original.indexOf(e.find), text: e.find }] : [...original.matchAll(new RegExp(e.find.source, 'g'))].map((m) => ({ index: m.index ?? 0, text: m[0] }));
        const m = matches[0]!;
        const pos = m.index + (offset % Math.max(1, m.text.length));
        const tampered = how === 'drop' ? original.slice(0, pos) + original.slice(pos + 1) : `${original}\n${m.text}`;
        const before = typeof e.find === 'string' ? tampered.split(e.find).length - 1 : [...tampered.matchAll(e.find)].length;
        fc.pre(before !== e.count);
        expect(codeOf(() => applyRows(row.file, tampered, emit))).toBe('patch_anchor');
      }),
      { numRuns: 80 },
    );
  });
});

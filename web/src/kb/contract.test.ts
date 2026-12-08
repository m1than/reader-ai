// @trace VEC-KBUI-2 FR-KBUI-12
// VEC-KBUI-2: every route entry of spec/fixtures/WEB-KB/knowledge.json parses with the client's valibot schemas
// (web/src/kb/knowledge-api.ts). `many`, `finding_body_max` and `finding_body_stress_chars` are not route bodies;
// `long.row` is a sector row and `long.sector` a sector body; the error bodies are `{error: <code>}`. The server side
// of the same fixture is server/tests/kb/test_web_fixture_db.py (paired with SRV-KB).
import * as v from 'valibot';
import { describe, expect, it } from 'vitest';
import { load } from '../app/testing/load';
import { fx } from './knowledge-testkit';

const schemasOf = async () => {
  const mod = await load(() => import('./knowledge-api'));
  expect(mod.schemas, 'the client exports its response schemas').toBeTypeOf('object');
  return mod.schemas as Record<string, v.GenericSchema>;
};

describe('the fixture against the client’s schemas (VEC-KBUI-2)', () => {
  it('parses every sectors, sector, finding, review, decision, turned, materials and open body', async () => {
    const s = await schemasOf();
    const f = fx();
    const cases: [string, unknown][] = [
      ['sectors', f.sectors_top],
      ['sectors', f.sectors_children],
      ['sectors', f.sectors_empty],
      ['sectors', { sectors: [f.long.row] }],
      ['sector', f.sector],
      ['sector', f.sector_empty],
      ['sector', f.long.sector],
      ['finding', f.finding],
      ['finding', f.finding_superseded],
      ['review', f.review],
      ['review', f.review_empty],
      ['decision', f.accept],
      ['decision', f.reject],
      ['turned', f.turned],
      ['turned', f.turned_empty],
      ['materials', f.materials],
      ['open', f.open],
      ['open', f.open_moved],
      ['open', f.open_empty],
    ];
    for (const [name, body] of cases) {
      expect(v.safeParse(s[name]!, body).success, `${name} parses`).toBe(true);
    }
  });

  it('holds the error bodies as {error: <code>}, the codes the client maps', () => {
    const f = fx();
    for (const entry of Object.values(f.errors) as { status: number; body: { error: string } }[]) {
      expect(typeof entry.body.error).toBe('string');
      expect(entry.status).toBeGreaterThanOrEqual(400);
    }
  });

  it('keeps the fixture’s synthetic long row inside the lengths the spec names', () => {
    const f = fx();
    expect(String(f.long.row.id).length).toBe(96);
    expect(String(f.long.row.title).length).toBe(200);
    expect(String(f.finding_body_max).length).toBe(240);
  });
});

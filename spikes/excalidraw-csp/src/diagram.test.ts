// Spike excalidraw-csp: unit and property tests of diagram/v1 (src/diagram.ts). The round trip uses the real
// `convertToExcalidrawElements` of @excalidraw/excalidraw 0.18.1 under jsdom, with a fixed text-metrics provider
// (jsdom has no canvas), so label sizes are deterministic.
import { convertToExcalidrawElements, setCustomTextMetricsProvider } from '@excalidraw/excalidraw';
import fc from 'fast-check';
import { beforeAll, describe, expect, it } from 'vitest';
import specsFile from '../fixtures/specs.json';
import hostile from '../fixtures/hostile-scene.json';
import {
  BLANK_LABEL,
  BOX,
  LIMITS,
  RELS,
  type DiagramSpec,
  type SceneElement,
  borderSegment,
  fromScene,
  layout,
  shownGraph,
  toExcalidraw,
  toSkeleton,
  toText,
  validate,
  validateScene,
} from './diagram';

const { _note: _, ...specs } = specsFile as unknown as Record<string, DiagramSpec> & { _note: string };
const clone = <T>(v: T): T => structuredClone(v);
const base = (): DiagramSpec => clone(specs['worked-en'] as DiagramSpec);
const errorsOf = (v: unknown): string[] => {
  const r = validate(v);
  return r.ok ? [] : r.errors;
};
const convert = (spec: DiagramSpec): SceneElement[] =>
  toExcalidraw(spec, convertToExcalidrawElements) as unknown as SceneElement[];

beforeAll(() => {
  // 8 px per character, 1.25 line height: deterministic, enough for binding and container sizing.
  setCustomTextMetricsProvider({ getLineWidth: (text: string) => [...text].length * 8 } as never);
});

/** Random valid specs: up to 12 nodes, up to 16 forward edges (a DAG), every node a concept, layout from the set. */
const arbSpec: fc.Arbitrary<DiagramSpec> = fc
  .record({
    n: fc.integer({ min: 1, max: LIMITS.nodes }),
    pairs: fc.array(fc.tuple(fc.nat(), fc.nat(), fc.constantFrom(...RELS)), { maxLength: 40 }),
    layout: fc.constantFrom('flow-lr', 'tree', 'layers', 'cycle', 'sequence' as const),
    role: fc.constantFrom('worked', 'draw' as const),
    // Labels up to the 60-character cap (long ones wrap): printable ASCII or any Unicode grapheme (punctuation,
    // symbols, combining marks), trimmed, without controls, format characters or line separators.
    labels: fc.array(
      fc
        .oneof(fc.string({ minLength: 1, maxLength: LIMITS.nodeLabel }), fc.string({ unit: 'grapheme', minLength: 1, maxLength: 30 }))
        .filter((s) => s.length > 0 && s === s.trim() && [...s].length <= LIMITS.nodeLabel && !/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\p{Cs}]/u.test(s)),
      { minLength: 12, maxLength: 12 },
    ),
  })
  .map(({ n, pairs, layout: l, role, labels }) => {
    const nodes = Array.from({ length: n }, (_v, i) => ({ id: `n${i}`, label: labels[i] ?? `n${i}`, concept: `con:c${i}` }));
    const seen = new Set<string>();
    const edges: DiagramSpec['edges'] = [];
    for (const [a, b, rel] of pairs) {
      const from = a % n;
      const to = b % n;
      if (from >= to || seen.has(`${from}|${to}|${rel}`) || edges.length >= LIMITS.edges) continue;
      seen.add(`${from}|${to}|${rel}`);
      edges.push({ id: `e${edges.length}`, from: `n${from}`, to: `n${to}`, rel, ...(rel === 'requires' ? {} : { cite: 'spn:s-1' }) });
    }
    return { id: 'dia:prop', layout: l, role, nodes, edges } as DiagramSpec;
  });

describe('validate', () => {
  it('accepts every fixture', () => {
    for (const [name, spec] of Object.entries(specs)) expect(errorsOf(spec), name).toEqual([]);
  });

  it('caps nodes at 12 and edges at 16', () => {
    const s = base();
    s.nodes = Array.from({ length: 13 }, (_v, i) => ({ id: `n${i}`, label: `N${i}`, concept: `con:n${i}` }));
    s.edges = [];
    expect(errorsOf(s)).toContain('diagram.nodes: more than 12');
    const t = clone(specs['max-ru'] as DiagramSpec);
    t.edges.push({ id: 'x17', from: 'a', to: 'l', rel: 'requires' });
    expect(errorsOf(t)).toContain('diagram.edges: more than 16');
  });

  it('refuses duplicate ids across nodes and edges', () => {
    const s = base();
    (s.nodes[1] as { id: string }).id = 'req';
    expect(errorsOf(s).some((e) => e.includes('duplicate "req"'))).toBe(true);
    const t = base();
    (t.edges[0] as { id: string }).id = 'hit';
    expect(errorsOf(t).some((e) => e.includes('duplicate "hit"'))).toBe(true);
  });

  it('refuses dangling and self edges and duplicate triples', () => {
    const s = base();
    (s.edges[0] as { to: string }).to = 'nowhere';
    expect(errorsOf(s)).toContain('diagram.edges[0].to: names no node (dangling)');
    const t = base();
    (t.edges[0] as { to: string }).to = 'req';
    expect(errorsOf(t)).toContain('diagram.edges[0]: self edge');
    const u = base();
    u.edges.push({ ...(u.edges[0] as DiagramSpec['edges'][number]), id: 'dup' });
    expect(errorsOf(u).some((e) => e.includes('duplicate edge req|lookup|flows_to'))).toBe(true);
  });

  it('needs a concept or a cite on every node and a cite on every edge except concept-to-concept requires', () => {
    const s = base();
    delete (s.nodes[0] as { concept?: string }).concept;
    expect(errorsOf(s)).toContain('diagram.nodes[0]: needs a concept or a cite');
    const t = base();
    delete (t.edges[0] as { cite?: string }).cite;
    expect(errorsOf(t).some((e) => e.startsWith('diagram.edges[0]: needs a cite'))).toBe(true);
    // A requires edge from a cite-only node (hit) is not concept-backed.
    const u = base();
    u.edges.push({ id: 'rq', from: 'hit', to: 'db', rel: 'requires' });
    expect(errorsOf(u).some((e) => e.startsWith('diagram.edges[8]: needs a cite'))).toBe(true);
    expect(errorsOf(specs['draw-en'])).toEqual([]);
  });

  it('refuses unknown fields, such as a link, at every level', () => {
    expect(errorsOf({ ...base(), link: 'https://x.invalid' })).toContain('diagram: unknown field "link"');
    const s = base();
    (s.nodes[0] as unknown as Record<string, unknown>).link = 'https://x.invalid';
    (s.edges[0] as unknown as Record<string, unknown>).html = '<b>x</b>';
    const errs = errorsOf(s);
    expect(errs).toContain('diagram.nodes[0]: unknown field "link"');
    expect(errs).toContain('diagram.edges[0]: unknown field "html"');
  });

  it('bounds labels and refuses control and bidi characters', () => {
    const s = base();
    (s.nodes[0] as { label: string }).label = 'x'.repeat(61);
    (s.edges[0] as { label?: string }).label = 'y'.repeat(41);
    (s.nodes[1] as { label: string }).label = `a${String.fromCodePoint(0x202e)}b`;
    (s.nodes[2] as { label: string }).label = ' padded';
    const errs = errorsOf(s);
    expect(errs).toContain('diagram.nodes[0].label: longer than 60 characters');
    expect(errs).toContain('diagram.edges[0].label: longer than 40 characters');
    expect(errs).toContain('diagram.nodes[1].label: control or bidi-override character');
    expect(errs).toContain('diagram.nodes[2].label: leading or trailing whitespace');
    // Every refused range, by code point (the source holds no invisible characters).
    for (const cp of [0x00, 0x0a, 0x1f, 0x7f, 0x9f, 0x200b, 0x200f, 0x2028, 0x2029, 0x202a, 0x202e, 0x2060, 0x2066, 0x2069, 0xfeff]) {
      const u = base();
      (u.nodes[0] as { label: string }).label = `a${String.fromCodePoint(cp)}b`;
      expect(errorsOf(u), cp.toString(16)).toContain('diagram.nodes[0].label: control or bidi-override character');
    }
    const t = base();
    (t.nodes[0] as { label: string }).label = 'ж'.repeat(60);
    (t.nodes[1] as { label: string }).label = 'f(x) = y, O(n²) — «ok»';
    expect(errorsOf(t)).toEqual([]);
  });

  it('refuses malformed ids and references', () => {
    expect(errorsOf({ ...base(), id: 'cache' })).toContain('diagram.id: must match dia:<slug>');
    const s = base();
    (s.nodes[0] as { concept?: string }).concept = 'javascript:alert(1)';
    (s.edges[0] as { cite?: string }).cite = 'https://x.invalid';
    const errs = errorsOf(s);
    expect(errs).toContain('diagram.nodes[0].concept: malformed reference');
    expect(errs).toContain('diagram.edges[0].cite: malformed reference');
  });

  it('allows a cycle only in the cycle layout', () => {
    const water = clone(specs['completion-ru'] as DiagramSpec);
    expect(errorsOf(water)).toEqual([]);
    expect(errorsOf({ ...water, layout: 'flow-lr' })).toEqual(['diagram: cycle in a flow-lr layout (only "cycle" allows one)']);
  });

  it('ties blank to the completion role and to existing ids', () => {
    expect(errorsOf({ ...base(), blank: ['req'] })).toContain('diagram.blank: only for the completion role');
    const w = clone(specs['completion-ru'] as DiagramSpec);
    expect(errorsOf({ ...w, blank: ['ghost'] })).toContain('diagram.blank: "ghost" names no node or edge');
    const { blank: _b, ...noBlank } = w;
    expect(errorsOf(noBlank)).toContain('diagram.blank: the completion role needs one');
    expect(errorsOf({ ...w, blank: [] })).toContain('diagram.blank: the completion role needs one');
  });

  it('refuses non-objects', () => {
    expect(errorsOf(null)).toEqual(['diagram: must be an object']);
    expect(errorsOf([])).toEqual(['diagram: must be an object']);
  });
});

describe('layout', () => {
  it('is deterministic and never overlaps two boxes (property)', () => {
    fc.assert(
      fc.property(arbSpec, (spec) => {
        expect(validate(spec).ok).toBe(true);
        const a = layout(spec);
        expect([...layout(clone(spec))]).toEqual([...a]);
        expect(a.size).toBe(spec.nodes.length);
        const pts = [...a.values()];
        for (let i = 0; i < pts.length; i += 1)
          for (let j = i + 1; j < pts.length; j += 1) {
            const p = pts[i] as { x: number; y: number };
            const q = pts[j] as { x: number; y: number };
            const apart = Math.abs(p.x - q.x) >= BOX.w || Math.abs(p.y - q.y) >= BOX.h;
            expect(apart).toBe(true);
          }
      }),
      { numRuns: 300, seed: 20261204 },
    );
  });

  it('starts and ends every arrow outside both boxes, pointing from source to target (property)', () => {
    const inside = (p: { x: number; y: number }, q: { x: number; y: number }) =>
      p.x >= q.x && p.x <= q.x + BOX.w && p.y >= q.y && p.y <= q.y + BOX.h;
    fc.assert(
      fc.property(arbSpec, (spec) => {
        const pos = layout(spec);
        for (const e of spec.edges) {
          const a = pos.get(e.from) as { x: number; y: number };
          const b = pos.get(e.to) as { x: number; y: number };
          const [s, t] = borderSegment(a, b);
          for (const box of [a, b]) {
            expect(inside(s, box)).toBe(false);
            expect(inside(t, box)).toBe(false);
          }
          // Same direction as the centre line.
          expect(Math.sign(Math.round(t.x - s.x))).toBe(Math.sign(Math.round(b.x - a.x)));
          expect(Math.sign(Math.round(t.y - s.y))).toBe(Math.sign(Math.round(b.y - a.y)));
        }
      }),
      { numRuns: 300, seed: 20261207 },
    );
  });

  it('puts every edge of a DAG forward in flow-lr (x) and tree/layers (y)', () => {
    fc.assert(
      fc.property(arbSpec, (spec) => {
        if (spec.layout === 'cycle' || spec.layout === 'sequence') return;
        const pos = layout(spec);
        for (const e of spec.edges) {
          const a = pos.get(e.from) as { x: number; y: number };
          const b = pos.get(e.to) as { x: number; y: number };
          if (spec.layout === 'flow-lr') expect(b.x).toBeGreaterThan(a.x);
          else expect(b.y).toBeGreaterThan(a.y);
        }
      }),
      { numRuns: 300, seed: 20261205 },
    );
  });
});

describe('toSkeleton / toExcalidraw', () => {
  it('keeps our ids, locks worked diagrams, blanks labels and edges for completion, drops edges for draw', () => {
    const worked = toSkeleton(specs['worked-en'] as DiagramSpec);
    expect(worked.filter((e) => e.type === 'rectangle')).toHaveLength(7);
    expect(worked.filter((e) => e.type === 'arrow')).toHaveLength(8);
    expect(worked.every((e) => (e as { locked?: boolean }).locked === true)).toBe(true);
    expect(worked.every((e) => (e as { link?: unknown }).link === undefined)).toBe(true);
    expect((worked[0] as { id?: string }).id).toBe('dia:synthetic-cache/req');

    const water = toSkeleton(specs['completion-ru'] as DiagramSpec);
    const rain = water.find((e) => (e as { id?: string }).id === 'dia:synthetic-water/rain') as { label?: { text: string } };
    expect(rain.label?.text).toBe(BLANK_LABEL);
    expect(water.filter((e) => e.type === 'arrow')).toHaveLength(3);

    const draw = toSkeleton(specs['draw-en'] as DiagramSpec);
    expect(draw.filter((e) => e.type === 'arrow')).toHaveLength(0);
    expect(draw.every((e) => (e as { locked?: boolean }).locked === false)).toBe(true);
  });

  it('converts with the real skeleton API: arrows bound at both ends, ids kept, output passes validateScene', () => {
    const els = convert(specs['worked-en'] as DiagramSpec);
    const arrows = els.filter((e) => e.type === 'arrow');
    expect(arrows).toHaveLength(8);
    for (const a of arrows) {
      expect(a.startBinding?.elementId).toMatch(/^dia:synthetic-cache\//);
      expect(a.endBinding?.elementId).toMatch(/^dia:synthetic-cache\//);
    }
    expect(els.some((e) => e.id === 'dia:synthetic-cache/req')).toBe(true);
    expect(validateScene({ elements: els, files: {} })).toMatchObject({ ok: true });
  });

  it('fromScene(toExcalidraw(spec)) recovers the shown graph (property, real converter)', () => {
    const norm = (g: ReturnType<typeof fromScene>) => ({
      nodes: [...g.nodes].map(({ id, label }) => ({ id, label })).sort((a, b) => a.id.localeCompare(b.id)),
      edges: [...g.edges].map((e) => `${e.from}|${e.rel ?? ''}|${e.to}|${e.label ?? ''}`).sort(),
    });
    fc.assert(
      fc.property(arbSpec, (spec) => {
        // P6 and note 7.1: the skeletons never carry a link, and the converted scene always passes validateScene.
        expect(toSkeleton(spec).every((e) => (e as { link?: unknown }).link === undefined)).toBe(true);
        const els = convert(spec);
        expect(els.every((e) => e.link === null || e.link === undefined)).toBe(true);
        expect(validateScene({ elements: els, files: {} })).toMatchObject({ ok: true });
        const back = fromScene(els);
        expect(back.unboundArrows).toBe(0);
        expect(back.freeTexts).toBe(0);
        expect(norm(back)).toEqual(norm(shownGraph(spec)));
      }),
      { numRuns: 100, seed: 20261206 },
    );
    for (const spec of Object.values(specs)) {
      const back = fromScene(convert(spec));
      const shown = shownGraph(spec);
      // A blanked node shows "?" on the canvas and is empty in the shown graph.
      const relabel = { ...shown, nodes: shown.nodes.map((n) => ({ ...n, label: n.label === '' ? BLANK_LABEL : n.label })) };
      expect(norm(back)).toEqual(norm(relabel));
    }
  });
});

describe('fromScene', () => {
  const rect = (id: string): SceneElement => ({ id, type: 'rectangle' });
  const label = (id: string, containerId: string, text: string): SceneElement => ({ id, type: 'text', containerId, text });

  it('reads a learner drawing: labelled shapes, bound arrows; counts unbound arrows and free text; skips deleted', () => {
    const g = fromScene([
      rect('s1'), label('t1', 's1', ' Sets '), rect('s2'), label('t2', 's2', 'Functions'), rect('s3'),
      { id: 'a1', type: 'arrow', startBinding: { elementId: 's1' }, endBinding: { elementId: 's2' } },
      label('t3', 'a1', 'needed by'),
      { id: 'a2', type: 'arrow', startBinding: { elementId: 's1' }, endBinding: null },
      { id: 'a3', type: 'arrow', startBinding: { elementId: 's1' }, endBinding: { elementId: 't1' } },
      { id: 'a4', type: 'arrow', startBinding: { elementId: 's2' }, endBinding: { elementId: 's3' }, isDeleted: true },
      { id: 'free', type: 'text', containerId: null, text: 'note' },
      { id: 'gone', type: 'rectangle', isDeleted: true },
    ]);
    expect(g.nodes).toEqual([{ id: 's1', label: 'Sets' }, { id: 's2', label: 'Functions' }, { id: 's3', label: '' }]);
    expect(g.edges).toEqual([{ from: 's1', to: 's2', label: 'needed by' }]);
    expect(g.unboundArrows).toBe(2);
    expect(g.freeTexts).toBe(1);
  });

  it('keeps a spec node id only on the original element: a duplicate (Ctrl+D copies customData) is a new node', () => {
    const data = { diagram: 'dia:x', node: 'n1' };
    const g = fromScene([
      { id: 'dia:x/n1', type: 'rectangle', customData: data },
      { id: 'copy-1', type: 'rectangle', customData: data },
      { id: 'forged', type: 'rectangle', customData: { diagram: 'dia:x', node: 'n2' } },
    ]);
    expect(g.nodes.map((n) => n.id)).toEqual(['n1', 'copy-1', 'forged']);
  });
});

describe('validateScene', () => {
  it('refuses the hostile fixture: link, image, embeddable, iframe and files', () => {
    const r = validateScene(hostile);
    expect(r.ok).toBe(false);
    const errs = r.ok ? [] : r.errors;
    expect(errs).toEqual(
      expect.arrayContaining([
        'scene.files: images are refused',
        'scene.elements[0]: link refused',
        'scene.elements[1]: type "image" refused',
        'scene.elements[2]: type "embeddable" refused',
        'scene.elements[2]: link refused',
        'scene.elements[3]: type "iframe" refused',
      ]),
    );
  });

  it('refuses oversize scenes and malformed input', () => {
    const many = Array.from({ length: 501 }, (_v, i) => ({ id: `r${i}`, type: 'rectangle' }));
    expect(validateScene({ elements: many })).toMatchObject({ ok: false });
    const big = [{ id: 't', type: 'text', text: 'x'.repeat(LIMITS.sceneBytes) }];
    expect(validateScene({ elements: big })).toMatchObject({ ok: false });
    expect(validateScene({})).toEqual({ ok: false, errors: ['scene: needs elements'] });
    expect(validateScene({ elements: [{ id: 'm', type: 'magicframe' }] })).toMatchObject({ ok: false });
  });
});

describe('toText', () => {
  it('renders the worked fixture in English, one line per node and edge', () => {
    expect(toText(shownGraph(specs['worked-en'] as DiagramSpec), 'en')).toBe(
      [
        'Nodes:', '- Request', '- Cache lookup', '- Hit', '- Miss', '- Database read', '- Cache fill', '- Response',
        'Connections:',
        '- Request → flows to → Cache lookup', '- Cache lookup → produces → Hit', '- Cache lookup → produces → Miss',
        '- Miss → causes → Database read (slow path)', '- Database read → flows to → Cache fill',
        '- Hit → flows to → Response (fast path)', '- Cache fill → flows to → Response',
        '- Hit → contrasts with → Miss',
      ].join('\n'),
    );
  });

  it('renders the completion fixture in Russian with the blank hidden, and a draw diagram with no edges', () => {
    expect(toText(shownGraph(specs['completion-ru'] as DiagramSpec), 'ru')).toBe(
      [
        'Узлы:', '- Испарение', '- Облака', '- (пропуск)', '- Реки и моря', 'Связи:',
        '- Испарение → производит → Облака', '- Облака → вызывает → (пропуск) (конденсация)',
        '- Реки и моря → переходит в → Испарение',
      ].join('\n'),
    );
    expect(toText(shownGraph(specs['draw-en'] as DiagramSpec), 'en').endsWith('Connections:\n- none')).toBe(true);
  });

  it('renders a scene graph read back from a drawing (edges without rel)', () => {
    const g = fromScene([
      { id: 's1', type: 'rectangle' }, { id: 't1', type: 'text', containerId: 's1', text: 'A' },
      { id: 's2', type: 'ellipse' }, { id: 't2', type: 'text', containerId: 's2', text: 'B' },
      { id: 'a', type: 'arrow', startBinding: { elementId: 's1' }, endBinding: { elementId: 's2' } },
    ]);
    expect(toText(g, 'en')).toBe('Nodes:\n- A\n- B\nConnections:\n- A → is linked to → B');
  });
});

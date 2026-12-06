// @trace FR-DIAGRAM-5 VEC-DIAGRAM-1
// diagram/v1 by code: VEC-DIAGRAM-1's valid and invalid cases with their reasons (one invalid case per refused
// code-point range), and toText in English and Russian for each role and for a graph item before and after.
import { describe, expect, it } from 'vitest';
import { BOUNDS } from './bounds';
import { REFUSED_RANGES, accessibleName, canvasRole, graphKey, hiddenEdges, shownEdges, toText, validate } from './spec';
import { SPECS, spec } from './testing';

describe('validate (VEC-DIAGRAM-1)', () => {
  it.each(Object.keys(SPECS.valid))('accepts %s', (name) => {
    const r = validate(SPECS.valid[name]);
    expect(r.ok ? [] : r.errors).toEqual([]);
  });

  it.each(SPECS.invalid.map((c) => [c.name, c] as const))('refuses %s with its reason', (_n, c) => {
    const r = validate(c.spec);
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(r.code).toBe('spec_invalid');
    expect(r.errors.join('\n')).toContain(c.reason);
  });

  it('has one invalid case for every refused code-point range', () => {
    const labels = SPECS.invalid.map((c) => JSON.stringify(c.spec));
    for (const [a] of REFUSED_RANGES) {
      const hit = SPECS.invalid.some((c) => {
        const s = c.spec as { nodes?: { label?: string }[] };
        return (s.nodes ?? []).some((n) => [...(n.label ?? '')].some((ch) => {
          const cp = ch.codePointAt(0) ?? 0;
          return REFUSED_RANGES.some(([x, y]) => x === a && cp >= x && cp <= y);
        }));
      });
      expect(hit, `range starting U+${a.toString(16)} (${labels.length} cases)`).toBe(true);
    }
  });

  it('reports every reason at once', () => {
    const r = validate({ id: 'nope', nodes: [{ id: 'A', label: '' }], edges: [], extra: 1 });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.errors.length).toBeGreaterThanOrEqual(5);
  });

  it('allows labels at the bounds and refuses one character more', () => {
    const base = spec('draw-en');
    const at = { ...base, nodes: base.nodes.map((n, i) => (i === 0 ? { ...n, label: 'x'.repeat(BOUNDS.node_label_chars) } : n)) };
    expect(validate(at).ok).toBe(true);
    const over = { ...base, nodes: base.nodes.map((n, i) => (i === 0 ? { ...n, label: 'x'.repeat(BOUNDS.node_label_chars + 1) } : n)) };
    expect(validate(over).ok).toBe(false);
  });
});

describe('roles and edges', () => {
  it('a completion with an empty blank is worked; none opens worked', () => {
    expect(canvasRole(spec('worked-en'), 'completion')).toBe('worked');
    expect(canvasRole(spec('completion-ru'), 'completion')).toBe('completion');
    expect(canvasRole(spec('completion-ru'), 'none')).toBe('worked');
  });

  it('shows all edges in worked, the non-blanked in completion, none in draw', () => {
    const s = spec('completion-ru');
    expect(shownEdges(s, 'worked').map((e) => e.id)).toEqual(['e1', 'e2', 'e3', 'e4']);
    expect(shownEdges(s, 'completion').map((e) => e.id)).toEqual(['e1', 'e2', 'e4']);
    expect(hiddenEdges(s, 'completion').map((e) => e.id)).toEqual(['e3']);
    expect(shownEdges(s, 'draw')).toEqual([]);
  });

  it('derives a graph key from the edges of the item rel', () => {
    expect(graphKey(spec('graph-en'), 'causes')).toEqual([['sun', 'heat'], ['heat', 'vapour'], ['heat', 'wind']]);
  });

  it('names the canvas by its first three labels', () => {
    expect(accessibleName(spec('worked-en'), 'worked', 'Diagram: ')).toBe('Diagram: Request, Cache lookup, Hit, …');
    expect(accessibleName(spec('completion-ru'), 'completion', 'Схема: ')).toBe('Схема: Море, Облако, ?, …');
  });
});

describe('toText (golden)', () => {
  it('worked, English', () => {
    expect(toText(spec('draw-en'), 'worked', 'en')).toBe(
      [
        'Nodes:', '- Sets', '- Ordered pairs', '- Relations', '- Functions', '- Graphs of functions',
        'Connections:', '- Sets → produces → Ordered pairs', '- Ordered pairs → is part of → Relations',
        '- Functions → is part of → Relations', '- Functions → produces → Graphs of functions',
      ].join('\n'),
    );
  });

  it('completion, Russian: blanked labels and edges hidden', () => {
    expect(toText(spec('completion-ru'), 'completion', 'ru')).toBe(
      [
        'Узлы:', '- Море', '- Облако', '- (пропуск)', '- Река',
        'Связи:', '- Море → производит → Облако (испарение)', '- Облако → вызывает → (пропуск)', '- Река → переходит в → Море',
      ].join('\n'),
    );
  });

  it('draw: no edge; worked Russian shows every edge', () => {
    expect(toText(spec('draw-en'), 'draw', 'en')).toBe(
      ['Nodes:', '- Sets', '- Ordered pairs', '- Relations', '- Functions', '- Graphs of functions', 'Connections:', '- none'].join('\n'),
    );
    expect(toText(spec('completion-ru'), 'worked', 'ru')).toContain('- Осадки → переходит в → Река');
  });

  it('a graph item: the nodes only before its outcome, every edge after', () => {
    const before = toText(spec('graph-en'), 'graph-before', 'en');
    expect(before).toBe(['Nodes:', '- Sunlight', '- Heat', '- Vapour', '- Wind'].join('\n'));
    expect(before).not.toContain('→');
    const after = toText(spec('graph-en'), 'graph-after', 'en');
    expect(after).toContain('- Sunlight → causes → Heat');
    expect(after).toContain('- Vapour → contrasts with → Wind');
  });
});

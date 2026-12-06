// @trace FR-DIAGRAM-6
// fromScene: bound, half-bound and unbound arrows; a self-loop; arrowheads; a duplicated given node; free text and
// text whose container was deleted; a labelled edge; a label in a new shape; new shapes; duplicates; deleted elements.
import { describe, expect, it } from 'vitest';
import { type SceneElement, fromScene } from './scene';
import { spec } from './testing';

const s = spec('draw-en');
const N = (id: string) => `${s.id}/${id}`;
const box = (id: string, extra: Partial<SceneElement> = {}): SceneElement => ({ id, type: 'rectangle', ...extra });
const given = s.nodes.map((n) => box(N(n.id), { customData: { diagram: s.id, node: n.id } }));
const arrow = (id: string, from: string | null, to: string | null, heads: [string | null, string | null] = [null, 'arrow'], extra: Partial<SceneElement> = {}): SceneElement => ({
  id, type: 'arrow',
  startBinding: from === null ? null : { elementId: from },
  endBinding: to === null ? null : { elementId: to },
  startArrowhead: heads[0], endArrowhead: heads[1], ...extra,
});
const text = (id: string, containerId: string | null): SceneElement => ({ id, type: 'text', text: 'x', containerId });

describe('fromScene (FR-DIAGRAM-6)', () => {
  it('reads a bound arrow with an end arrowhead as (start, end) and a start arrowhead as (end, start)', () => {
    const r = fromScene([...given, arrow('a1', N('sets'), N('pairs')), arrow('a2', N('func'), N('rel'), ['arrow', null])], s);
    expect(r.pairs).toEqual([['sets', 'pairs'], ['rel', 'func']]);
    expect(r).toMatchObject({ unbound_arrows: 0, undirected_arrows: 0, free_texts: 0, new_shapes: 0 });
  });

  it('counts both or no arrowheads as undirected', () => {
    const r = fromScene([...given, arrow('a1', N('sets'), N('pairs'), ['arrow', 'arrow']), arrow('a2', N('sets'), N('rel'), [null, null])], s);
    expect(r.pairs).toEqual([]);
    expect(r.undirected_arrows).toBe(2);
  });

  it('counts half-bound, unbound, self-loop and arrows bound to a new shape as unbound', () => {
    const r = fromScene([
      ...given, box('mine'),
      arrow('a1', N('sets'), null), arrow('a2', null, null), arrow('a3', N('sets'), N('sets')), arrow('a4', N('sets'), 'mine'),
      arrow('a5', N('sets'), 'gone'),
    ], s);
    expect(r.pairs).toEqual([]);
    expect(r.unbound_arrows).toBe(5);
    expect(r.new_shapes).toBe(1);
  });

  it('reads a duplicated given node (same customData, new id) as a new shape, never as the node', () => {
    const copy = box('copy-1', { customData: { diagram: s.id, node: 'sets' } });
    const r = fromScene([...given, copy, arrow('a1', 'copy-1', N('pairs'))], s);
    expect(r.pairs).toEqual([]);
    expect(r.new_shapes).toBe(1);
    expect(r.unbound_arrows).toBe(1);
  });

  it('counts free text and text whose container was deleted; bound labels are not free', () => {
    const r = fromScene([
      ...given, text('t-label', N('sets')), text('t-free', null), text('t-orphan', 'deleted-box'),
      box('deleted-box', { isDeleted: true }),
      arrow('a1', N('sets'), N('pairs')), text('t-edge', 'a1'),
      box('mine'), text('t-mine', 'mine'),
    ], s);
    expect(r.free_texts).toBe(2);
    expect(r.pairs).toEqual([['sets', 'pairs']]);
    expect(r.new_shapes).toBe(1);
  });

  it('deduplicates pairs and ignores deleted elements', () => {
    const r = fromScene([
      ...given,
      arrow('a1', N('sets'), N('pairs')), arrow('a2', N('sets'), N('pairs')),
      arrow('a3', N('func'), N('graphs'), [null, 'arrow'], { isDeleted: true }),
      arrow('a4', N('func'), N('rel')),
    ], s);
    expect(r.pairs).toEqual([['sets', 'pairs'], ['func', 'rel']]);
  });

  it('a deleted given node unbinds its arrows', () => {
    const els = given.map((g) => (g.id === N('pairs') ? { ...g, isDeleted: true } : g));
    const r = fromScene([...els, arrow('a1', N('sets'), N('pairs'))], s);
    expect(r.pairs).toEqual([]);
    expect(r.unbound_arrows).toBe(1);
  });
});

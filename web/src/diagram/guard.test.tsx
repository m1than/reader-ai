// @trace FR-DIAGRAM-9
// The in-session guard: one updateScene that removes or restores whatever an onChange brought in (a link, a frame, an
// iframe element, a foreign font, a moved or deleted given node, an edited label, a moved or deleted shown edge), none
// for the re-entrant onChange or for drawing an arrow to a given node; the baseline after the package's first restore
// and after the component's own updates; onLinkOpen prevents default.
import './testing';
import { act, render, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import Canvas, { type CanvasHandle } from './Canvas';
import { type SceneElement, guard, protectedIds } from './scene';
import type { CanvasRole, DiagramSpec } from './spec';
import { change, stub } from './testing-package';
import { spec } from './testing';

vi.mock('@excalidraw/excalidraw', async (importOriginal) => {
  const real = await importOriginal<typeof import('@excalidraw/excalidraw')>();
  const fake = await import('./testing-package');
  return { convertToExcalidrawElements: real.convertToExcalidrawElements, Excalidraw: fake.Excalidraw, MainMenu: fake.MainMenu };
});

const mount = async (s: DiagramSpec, role: CanvasRole) => {
  let handle: CanvasHandle | null = null;
  const onGuard = vi.fn();
  render(<Canvas spec={s} role={role} lang="en" uiLang="en" theme="light" onReady={(h) => { handle = h; }} onGuard={onGuard} />);
  await waitFor(() => expect(handle).not.toBeNull());
  const api = stub.api!;
  api.updates = [];
  return { api, onGuard, handle: handle as unknown as CanvasHandle };
};
const edit = (els: readonly SceneElement[], id: string, patch: Record<string, unknown>): SceneElement[] =>
  els.map((e) => (e.id === id ? { ...e, ...patch } : e));

beforeEach(() => {
  stub.props = null;
  stub.api = null;
});

describe('guard (pure)', () => {
  it('restores every compared field of a given node and leaves boundElements and versions alone', () => {
    const s = spec('draw-en');
    const base: SceneElement[] = [{ id: `${s.id}/sets`, type: 'rectangle', x: 0, y: 0, width: 200, height: 72, angle: 0, locked: false, isDeleted: false, version: 1 }];
    const keep = protectedIds(s, 'draw');
    for (const [field, value] of [['x', 5], ['y', 5], ['width', 9], ['height', 9], ['angle', 1], ['locked', true], ['isDeleted', true]] as const) {
      const g = guard(edit(base, `${s.id}/sets`, { [field]: value }), base, keep);
      expect(g.changed, field).toBe(true);
      expect(g.elements[0]?.[field], field).toEqual(base[0]?.[field]);
    }
    const bound = guard(edit(base, `${s.id}/sets`, { boundElements: [{ id: 'a', type: 'arrow' }], version: 7, versionNonce: 3, updated: 9, seed: 2 }), base, keep);
    expect(bound.changed).toBe(false);
  });

  it('restores a given node removed from the scene altogether', () => {
    const s = spec('draw-en');
    const base: SceneElement[] = [{ id: `${s.id}/sets`, type: 'rectangle', x: 0, y: 0 }];
    const g = guard([], base, protectedIds(s, 'draw'));
    expect(g.changed).toBe(true);
    expect(g.elements.map((e) => e.id)).toEqual([`${s.id}/sets`]);
  });
});

describe('Canvas guard (FR-DIAGRAM-9)', () => {
  it('passes onPaste false and prevents every link from opening', async () => {
    await mount(spec('draw-en'), 'draw');
    expect((stub.props?.onPaste as () => boolean)()).toBe(false);
    const ev = new CustomEvent('open', { cancelable: true });
    (stub.props?.onLinkOpen as (el: unknown, e: Event) => void)({}, ev);
    expect(ev.defaultPrevented).toBe(true);
  });

  it('removes or restores everything refused in one updateScene; the re-entrant onChange makes none', async () => {
    const s = spec('draw-en');
    const { api, onGuard } = await mount(s, 'draw');
    const base = api.getSceneElements();
    let els = edit(base, `${s.id}/sets`, { link: 'https://example.invalid', x: 999, locked: true });
    els = edit(els, `${s.id}/pairs`, { isDeleted: true });
    const label = base.find((e) => e.type === 'text' && e.containerId === `${s.id}/rel`)!;
    els = edit(els, label.id, { text: 'hijacked', originalText: 'hijacked' });
    els = [
      ...els,
      { id: 'frame-1', type: 'frame' },
      { id: 'iframe-1', type: 'iframe' },
      { id: 'font-1', type: 'text', text: 'x', fontFamily: 1, containerId: null },
      { id: 'link-1', type: 'rectangle', link: 'https://example.invalid/phish' },
    ];
    act(() => change(els));
    expect(api.updates).toHaveLength(1);
    expect(onGuard).toHaveBeenCalledTimes(1);
    const out = api.updates[0]!;
    expect(out.some((e) => e.type === 'frame' || e.type === 'iframe')).toBe(false);
    expect(out.filter((e) => e.link != null)).toEqual([]);
    expect(out.find((e) => e.id === 'font-1')?.fontFamily).toBe(5);
    const sets = out.find((e) => e.id === `${s.id}/sets`)!;
    const sets0 = base.find((e) => e.id === `${s.id}/sets`)!;
    expect([sets.x, sets.locked]).toEqual([sets0.x, sets0.locked]);
    expect(out.find((e) => e.id === `${s.id}/pairs`)?.isDeleted).toBe(false);
    expect(out.find((e) => e.id === label.id)?.originalText).toBe(label.originalText);
    act(() => change(api.getSceneElements()));
    expect(api.updates).toHaveLength(1);
  });

  it('restores a given node the package moved by mutating the element object in place (the baseline is a copy)', async () => {
    const s = spec('draw-en');
    const { api } = await mount(s, 'draw');
    const x0 = api.getSceneElements().find((e) => e.id === `${s.id}/sets`)!.x;
    const live = api.scene.find((e) => e.id === `${s.id}/sets`) as { x: number; version: number };
    live.x = 999;
    live.version += 1;
    act(() => change(api.scene));
    expect(api.updates).toHaveLength(1);
    expect(api.updates[0]!.find((e) => e.id === `${s.id}/sets`)?.x).toBe(x0);
  });

  it('restores a deleted and a moved shown edge in completion', async () => {
    const s = spec('completion-ru');
    const { api } = await mount(s, 'completion');
    const base = api.getSceneElements();
    act(() => change(edit(edit(base, `${s.id}/e1`, { isDeleted: true }), `${s.id}/e2`, { x: 500, startArrowhead: 'arrow' })));
    expect(api.updates).toHaveLength(1);
    const out = api.updates[0]!;
    const e1 = out.find((e) => e.id === `${s.id}/e1`)!;
    const e2 = out.find((e) => e.id === `${s.id}/e2`)!;
    expect(e1.isDeleted).toBe(false);
    expect([e2.x, e2.startArrowhead]).toEqual([base.find((e) => e.id === `${s.id}/e2`)!.x, null]);
  });

  it('makes no update when an arrow is drawn to a given node (binding and version fields only)', async () => {
    const s = spec('draw-en');
    const { api } = await mount(s, 'draw');
    const base = api.getSceneElements();
    const els = [
      ...edit(base, `${s.id}/sets`, { boundElements: [{ id: 'mine', type: 'arrow' }], version: 99, versionNonce: 5 }),
      { id: 'mine', type: 'arrow', startBinding: { elementId: `${s.id}/sets` }, endBinding: null, endArrowhead: 'arrow' },
    ];
    act(() => change(els));
    expect(api.updates).toHaveLength(0);
  });

  it('takes the baseline after the first restore and after its own updates, so a view at rest is never changed', async () => {
    const s = spec('graph-en');
    const { api, handle } = await mount(s, 'draw');
    act(() => change(api.getSceneElements()));
    expect(api.updates).toHaveLength(0);
    act(() => handle.addPair(['sun', 'heat']));
    expect(api.updates).toHaveLength(1);
    act(() => change(api.getSceneElements()));
    expect(api.updates).toHaveLength(1);
  });

  it('gives up a scene the guard cannot hold (fail closed)', async () => {
    const s = spec('draw-en');
    const onRefused = vi.fn();
    render(<Canvas spec={s} role="draw" lang="en" uiLang="en" theme="light" onRefused={onRefused} onReady={() => undefined} />);
    await waitFor(() => expect(stub.api?.updates.length).toBeGreaterThan(0));
    for (let i = 0; i < 7; i += 1) act(() => change([...stub.api!.getSceneElements(), { id: `l${i}`, type: 'rectangle', link: 'x' }]));
    expect(onRefused).toHaveBeenCalledTimes(1);
  });
});

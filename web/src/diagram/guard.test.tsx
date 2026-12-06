// @trace FR-DIAGRAM-9
// The in-session guard: one updateScene that removes or restores whatever an onChange brought in (a link, a frame, an
// iframe element, a foreign font, a moved or deleted given node, an edited label, a second label from the label
// editor, a moved or deleted shown edge), none for the onChange the update itself triggers (the stand-in calls it after
// every update, as the package does) or for drawing an arrow to a given node; the baseline after the first restore and
// after the component's own updates; fail closed when an update does not hold; onLinkOpen prevents default.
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
  return {
    convertToExcalidrawElements: real.convertToExcalidrawElements, CaptureUpdateAction: real.CaptureUpdateAction,
    Excalidraw: fake.Excalidraw, MainMenu: fake.MainMenu,
  };
});

const settle = () => act(async () => {
  for (let i = 0; i < 5; i += 1) await Promise.resolve();
});
const mount = async (s: DiagramSpec, role: CanvasRole, extra: { onRefused?: () => void } = {}) => {
  let handle: CanvasHandle | null = null;
  const onGuard = vi.fn();
  render(<Canvas spec={s} role={role} lang="en" uiLang="en" theme="light" onReady={(h) => { handle = h; }} onGuard={onGuard} {...extra} />);
  await waitFor(() => expect(handle).not.toBeNull(), { timeout: 10_000 });
  await settle();
  const api = stub.api!;
  api.updates = [];
  return { api, onGuard, handle: handle as unknown as CanvasHandle };
};
const edit = (els: readonly SceneElement[], id: string, patch: Record<string, unknown>): SceneElement[] =>
  els.map((e) => (e.id === id ? { ...e, ...patch } : e));
const doChange = async (els: readonly SceneElement[]) => {
  await act(async () => change(els));
  await settle();
};

beforeEach(() => {
  stub.props = null;
  stub.api = null;
  stub.ignoreUpdates = false;
});

describe('guard (pure)', () => {
  const s = spec('draw-en');
  const N = `${s.id}/sets`;
  const keep = protectedIds(s, 'draw');

  it('restores every compared field of a given node and leaves arrow bindings and versions alone', () => {
    const base: SceneElement[] = [{ id: N, type: 'rectangle', x: 0, y: 0, width: 200, height: 72, angle: 0, locked: false, isDeleted: false, version: 1 }];
    for (const [field, value] of [['x', 5], ['y', 5], ['width', 9], ['height', 9], ['angle', 1], ['locked', true], ['isDeleted', true]] as const) {
      const g = guard(edit(base, N, { [field]: value }), base, keep);
      expect(g.changed, field).toBe(true);
      expect(g.elements[0]?.[field], field).toEqual(base[0]?.[field]);
    }
    const bound = guard(edit(base, N, { boundElements: [{ id: 'a', type: 'arrow' }], version: 7, versionNonce: 3, updated: 9, seed: 2 }), base, keep);
    expect(bound.changed).toBe(false);
  });

  it('holds the label: a dropped boundElements entry is restored and a second bound label is deleted', () => {
    const base: SceneElement[] = [
      { id: N, type: 'rectangle', x: 0, y: 0, boundElements: [{ id: 'L', type: 'text' }] },
      { id: 'L', type: 'text', containerId: N, text: 'Sets', originalText: 'Sets', fontFamily: 5 },
    ];
    // The package's label editor: the entry dropped, the original label deleted, then a second label bound.
    const now: SceneElement[] = [
      { id: N, type: 'rectangle', x: 0, y: 0, boundElements: [{ id: 'L2', type: 'text' }, { id: 'arrow-1', type: 'arrow' }] },
      { id: 'L', type: 'text', containerId: N, text: 'Sets', originalText: 'Sets', fontFamily: 5, isDeleted: true },
      { id: 'L2', type: 'text', containerId: N, text: 'SECOND', originalText: 'SECOND', fontFamily: 5 },
    ];
    const g = guard(now, base, keep);
    expect(g.changed).toBe(true);
    const node = g.elements.find((e) => e.id === N)!;
    expect(node.boundElements).toEqual([{ id: 'arrow-1', type: 'arrow' }, { id: 'L', type: 'text' }]);
    expect(g.elements.find((e) => e.id === 'L')?.isDeleted ?? false).toBe(false);
    expect(g.elements.find((e) => e.id === 'L2')?.isDeleted).toBe(true);
    // Idempotent: the guarded scene needs nothing more.
    expect(guard(g.elements, base, keep).changed).toBe(false);
  });

  it('restores a given node removed from the scene altogether, and drops refused types even when deleted', () => {
    const base: SceneElement[] = [{ id: N, type: 'rectangle', x: 0, y: 0 }];
    const g = guard([{ id: 'f', type: 'iframe', isDeleted: true }], base, keep);
    expect(g.changed).toBe(true);
    expect(g.elements.map((e) => e.id)).toEqual([N]);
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

  it('removes or restores everything refused in one updateScene; the onChange it triggers makes none', async () => {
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
    await doChange(els);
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
  });

  it('holds a given node\'s label against the label editor (a second label), and settles', async () => {
    const s = spec('draw-en');
    const { api } = await mount(s, 'draw');
    const N = `${s.id}/sets`;
    const base = api.getSceneElements();
    const label = base.find((e) => e.type === 'text' && e.containerId === N)!;
    const els = [
      ...edit(edit(base, N, { boundElements: [{ id: 'second', type: 'text' }] }), label.id, { isDeleted: true }),
      { id: 'second', type: 'text', text: 'SECOND', originalText: 'SECOND', fontFamily: 5, containerId: N },
    ];
    await doChange(els);
    expect(api.updates).toHaveLength(1);
    const live = api.getSceneElements().filter((e) => e.type === 'text' && e.containerId === N && e.isDeleted !== true);
    expect(live.map((e) => e.originalText)).toEqual([label.originalText]);
  });

  it('restores a given node the package moved by mutating the element object in place (the baseline is a copy)', async () => {
    const s = spec('draw-en');
    const { api } = await mount(s, 'draw');
    const x0 = api.getSceneElements().find((e) => e.id === `${s.id}/sets`)!.x;
    const live = api.scene.find((e) => e.id === `${s.id}/sets`) as { x: number; version: number };
    live.x = 999;
    live.version += 1;
    await doChange(api.scene);
    expect(api.updates).toHaveLength(1);
    expect(api.updates[0]!.find((e) => e.id === `${s.id}/sets`)?.x).toBe(x0);
  });

  it('restores a deleted and a moved shown edge in completion', async () => {
    const s = spec('completion-ru');
    const { api } = await mount(s, 'completion');
    const base = api.getSceneElements();
    await doChange(edit(edit(base, `${s.id}/e1`, { isDeleted: true }), `${s.id}/e2`, { x: 500, startArrowhead: 'arrow' }));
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
    const sets = base.find((e) => e.id === `${s.id}/sets`)!;
    const els = [
      ...edit(base, `${s.id}/sets`, { boundElements: [...(sets.boundElements ?? []), { id: 'mine', type: 'arrow' }], version: 99, versionNonce: 5 }),
      { id: 'mine', type: 'arrow', startBinding: { elementId: `${s.id}/sets` }, endBinding: null, endArrowhead: 'arrow' },
    ];
    await doChange(els);
    expect(api.updates).toHaveLength(0);
  });

  it('takes the baseline after the first restore and after its own updates, so a view at rest is never changed', async () => {
    const s = spec('graph-en');
    const { api, handle } = await mount(s, 'draw');
    await doChange(api.getSceneElements());
    expect(api.updates).toHaveLength(0);
    await act(async () => handle.addPair(['sun', 'heat']));
    await settle();
    expect(api.updates).toHaveLength(1);
    await doChange(api.getSceneElements());
    expect(api.updates).toHaveLength(1);
  });

  it('gives up a scene whose correction does not hold (fail closed)', async () => {
    const s = spec('draw-en');
    const onRefused = vi.fn();
    const { api } = await mount(s, 'draw', { onRefused });
    stub.ignoreUpdates = true;
    // The package holds a linked element and does not take the correction.
    api.scene = [...api.getSceneElements(), { id: 'l', type: 'rectangle', link: 'https://example.invalid' }];
    await doChange(api.scene);
    expect(onRefused).toHaveBeenCalledTimes(1);
  });
});

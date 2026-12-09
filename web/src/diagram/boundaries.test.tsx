// @trace FR-DIAGRAM-7 FR-DIAGRAM-8
// Every boundary: a hostile initial scene shows the text equivalent and never reaches the package; the component
// receives only the elements of an accepted scene; the window listener stops a paste whose focus is in a canvas
// container and lets others through; a click on the context menu's Paste item is cancelled; drop and dragover stop at
// the container; no module of web/src/diagram stores, exports or posts a scene; every update the component makes and
// every scene it reports passes validateScene (an oversized learner scene is given up and the host's controls go).
import './testing';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { DiagramView } from './DiagramView';
import { CANVAS_ATTR, stopDrops } from './keys';
import { CanvasBox } from './parts';
import { spec } from './testing';
import { change, stub } from './testing-package';

const hostile = vi.hoisted(() => ({ on: false }));
vi.mock('@excalidraw/excalidraw', async (importOriginal) => {
  const real = await importOriginal<typeof import('@excalidraw/excalidraw')>();
  const fake = await import('./testing-package');
  return {
    convertToExcalidrawElements: (sk: Parameters<typeof real.convertToExcalidrawElements>[0], o: Parameters<typeof real.convertToExcalidrawElements>[1]) =>
      hostile.on
        ? [{ id: 'hostile-link', type: 'rectangle', link: 'https://example.invalid/phish' }, { id: 'hostile-iframe', type: 'iframe' }]
        : real.convertToExcalidrawElements(sk, o),
    CaptureUpdateAction: real.CaptureUpdateAction,
    Excalidraw: fake.Excalidraw,
    MainMenu: fake.MainMenu,
  };
});

describe('serve (FR-DIAGRAM-8 (a), FR-DIAGRAM-7)', () => {
  it('a hostile initial scene shows the line and the text equivalent; the package never renders', async () => {
    hostile.on = true;
    stub.renders = 0;
    render(<CanvasBox spec={spec('worked-en')} role="worked" lang="en" fallbackView="worked" />);
    // The lazy canvas imports the real converter: generous waits, so a busy machine does not fail the gate.
    expect(await screen.findByText('This diagram cannot be shown.', {}, { timeout: 10_000 })).toBeTruthy();
    expect(screen.getByText(/Request → flows to → Cache lookup/)).toBeTruthy();
    expect(stub.renders).toBe(0);
    hostile.on = false;
  });

  it('the component receives only the elements of an accepted scene', async () => {
    stub.props = null;
    render(<CanvasBox spec={spec('worked-en')} role="worked" lang="en" fallbackView="worked" />);
    await waitFor(() => expect(stub.props).not.toBeNull(), { timeout: 10_000 });
    const props = stub.props as Record<string, unknown> | null;
    const initial = props?.initialData as Record<string, unknown>;
    expect(Object.keys(initial).sort()).toEqual(['elements', 'scrollToContent']);
    expect('appState' in initial || 'files' in initial).toBe(false);
  });
});

describe('every update and every report passes validateScene (FR-DIAGRAM-8 (a), (e))', () => {
  const settle = () => act(async () => {
    for (let i = 0; i < 5; i += 1) await Promise.resolve();
  });
  const mountView = async () => {
    stub.api = null;
    const s = spec('completion-ru');
    const handles: { addPair: (p: readonly [string, string]) => void }[] = [];
    render(<DiagramView spec={s} role="completion" lang="ru" cellId="c" sessionId={null} post={async () => new Response()} onCanvas={(h) => handles.push(h)} />);
    await waitFor(() => expect(handles).toHaveLength(1), { timeout: 10_000 });
    await settle();
    return { s, handle: handles[0]!, api: stub.api! };
  };
  const rects = (n: number) => Array.from({ length: n }, (_, i) => ({ id: `r${i}`, type: 'rectangle' }));

  it('an oversized learner scene is never reported: the canvas is given up and the controls withdrawn', async () => {
    const { api } = await mountView();
    expect(screen.getByRole('button', { name: 'Check' })).toBeTruthy();
    api.scene = [...api.getSceneElements(), ...rects(501)];
    await act(async () => change(api.scene));
    await settle();
    expect(screen.getByText('This diagram cannot be shown.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Check' })).toBeNull();
    expect(screen.queryByRole('group', { name: 'Arrows by keyboard' })).toBeNull();
  });

  it('the keyboard form never pushes a refused scene to the package', async () => {
    const { api, handle } = await mountView();
    api.scene = [...api.getSceneElements(), ...rects(500 - api.getSceneElements().length)];
    api.updates = [];
    await act(async () => handle.addPair(['sea', 'river']));
    await settle();
    expect(api.updates).toEqual([]);
    expect(screen.getByText('This diagram cannot be shown.')).toBeTruthy();
  });
});

describe('paste (FR-DIAGRAM-8 (b))', () => {
  it('stops a paste whose focus is in a canvas container and lets others through', async () => {
    await import('./parts');
    document.body.innerHTML = `<div ${CANVAS_ATTR}="edit"><textarea id="label" class="excalidraw-wysiwyg"></textarea></div><textarea id="outside"></textarea>`;
    const pkg = vi.fn();
    document.addEventListener('paste', pkg);
    const paste = (id: string) => {
      const ev = new Event('paste', { bubbles: true, cancelable: true });
      document.getElementById(id)?.dispatchEvent(ev);
      return ev.defaultPrevented;
    };
    expect(paste('label')).toBe(true);
    expect(pkg).not.toHaveBeenCalled();
    expect(paste('outside')).toBe(false);
    expect(pkg).toHaveBeenCalledTimes(1);
    document.removeEventListener('paste', pkg);
  });

  it("cancels a click on the context menu's Paste item", async () => {
    await import('./parts');
    document.body.innerHTML = `<div class="context-menu"><li data-testid="paste"><button id="p">Paste</button></li><li data-testid="copy"><button id="c">Copy</button></li></div>`;
    const handler = vi.fn();
    document.addEventListener('click', handler);
    const p = new MouseEvent('click', { bubbles: true, cancelable: true });
    document.getElementById('p')?.dispatchEvent(p);
    expect(p.defaultPrevented).toBe(true);
    expect(handler).not.toHaveBeenCalled();
    document.getElementById('c')?.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
    expect(handler).toHaveBeenCalledTimes(1);
    document.removeEventListener('click', handler);
  });
});

describe('drop (FR-DIAGRAM-8 (c))', () => {
  it('stops drop and dragover inside the container before the package sees them', () => {
    document.body.innerHTML = `<div id="box"><div id="pkg"></div></div>`;
    const box = document.getElementById('box') as HTMLElement;
    const pkg = vi.fn();
    document.getElementById('pkg')?.addEventListener('drop', pkg);
    document.getElementById('pkg')?.addEventListener('dragover', pkg);
    const off = stopDrops(box);
    for (const type of ['drop', 'dragover']) {
      const ev = new Event(type, { bubbles: true, cancelable: true });
      document.getElementById('pkg')?.dispatchEvent(ev);
      expect(ev.defaultPrevented, type).toBe(true);
    }
    expect(pkg).not.toHaveBeenCalled();
    off();
  });
});

describe('store (FR-DIAGRAM-8 (e))', () => {
  it('no module of web/src/diagram stores, exports or serialises a scene; only events.ts fetches', () => {
    const dir = join(import.meta.dirname);
    const sources = readdirSync(dir).filter((f) => /\.(ts|tsx)$/.test(f) && !/\.test\.tsx?$|^testing/.test(f));
    expect(sources).toContain('Canvas.tsx');
    for (const f of sources) {
      const text = readFileSync(join(dir, f), 'utf8');
      expect(text, f).not.toMatch(/localStorage|sessionStorage|indexedDB|serializeAsJSON|exportTo(Svg|Blob|Canvas|Clipboard)|loadFromBlob|\bsaveAs\(|createObjectURL/);
      if (f !== 'events.ts') expect(text, f).not.toMatch(/\bfetch\(/);
    }
    const events = readFileSync(join(dir, 'events.ts'), 'utf8');
    expect(events).not.toMatch(/\belements\b/);
  });
});

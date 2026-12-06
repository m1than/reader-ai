// @trace FR-DIAGRAM-11
// The shortcut filter: exactly ALLOWED_KEYS per view, the editing keys in the label editor; the window listener is
// registered before Canvas.tsx is imported and ignores keys whose focus is outside every canvas container.
import { describe, expect, it, vi } from 'vitest';

const canvasImported = vi.hoisted(() => ({ value: false }));
vi.mock('./Canvas', () => {
  canvasImported.value = true;
  return { default: () => null };
});

const k = (key: string, mods: Partial<{ ctrl: boolean; meta: boolean; shift: boolean; alt: boolean; code: string }> = {}) => ({
  key, code: mods.code ?? '', ctrlKey: mods.ctrl ?? false, metaKey: mods.meta ?? false, shiftKey: mods.shift ?? false, altKey: mods.alt ?? false,
});

describe('the window listener (FR-DIAGRAM-11)', () => {
  it('is registered by module code before Canvas.tsx is imported', async () => {
    const add = vi.spyOn(window, 'addEventListener');
    await import('./parts');
    const keys = await import('./keys');
    expect(keys.guardsInstalled()).toBe(true);
    expect(add.mock.calls.some(([type, , capture]) => type === 'keydown' && capture === true)).toBe(true);
    expect(add.mock.calls.some(([type, , capture]) => type === 'paste' && capture === true)).toBe(true);
    expect(canvasImported.value).toBe(false);
  });

  it('stops blocked keys inside a canvas container, lets allowed ones and keys outside every container through', async () => {
    const { CANVAS_ATTR } = await import('./keys');
    await import('./parts');
    document.body.innerHTML = `<div ${CANVAS_ATTR}="edit"><div class="excalidraw" tabindex="0"></div><textarea class="excalidraw-wysiwyg"></textarea></div><input id="outside">`;
    const inner = document.querySelector('.excalidraw') as HTMLElement;
    const editor = document.querySelector('textarea') as HTMLElement;
    const outside = document.querySelector('#outside') as HTMLElement;
    const seen = vi.fn();
    document.addEventListener('keydown', seen);
    const press = (target: HTMLElement, init: KeyboardEventInit) => {
      const ev = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init });
      target.dispatchEvent(ev);
      return ev.defaultPrevented;
    };
    for (const init of [{ key: 'o', ctrlKey: true }, { key: 's', ctrlKey: true }, { key: 'E', ctrlKey: true, shiftKey: true }, { key: 'k', metaKey: true }, { key: 'k', ctrlKey: true }, { key: '/', ctrlKey: true }, { key: 'P', ctrlKey: true, shiftKey: true }, { key: '?', shiftKey: true }, { key: 'f' }, { key: '9' }, { key: 'k' }])
      expect(press(inner, init), JSON.stringify(init)).toBe(true);
    expect(seen).not.toHaveBeenCalled();
    expect(press(inner, { key: 'a' })).toBe(false);
    expect(press(inner, { key: 'z', ctrlKey: true })).toBe(false);
    expect(press(editor, { key: 'f' })).toBe(false);
    expect(press(editor, { key: 'k', ctrlKey: true })).toBe(true);
    expect(press(outside, { key: 's', ctrlKey: true })).toBe(false);
    expect(seen).toHaveBeenCalledTimes(4);
  });
});

describe('keyAllowed (FR-DIAGRAM-11)', () => {
  it('passes exactly ALLOWED_KEYS of each view', async () => {
    const { ALLOWED_KEYS, comboMatches, keyAllowed } = await import('./keys');
    for (const view of ['view', 'edit'] as const) {
      for (const c of ALLOWED_KEYS[view]) {
        const e = { key: c.key ?? '!', code: c.code ?? '', ctrlKey: c.mod ?? false, metaKey: false, shiftKey: c.shift ?? false, altKey: false };
        expect(keyAllowed(view, e, false), `${view} ${JSON.stringify(c)}`).toBe(true);
        expect(comboMatches(c, { ...e, altKey: true })).toBe(false);
      }
    }
    const blocked = [k('o', { ctrl: true }), k('s', { meta: true }), k('e', { ctrl: true, shift: true }), k('k', { meta: true }), k('?', { shift: true }), k('f'), k('9'), k('k'), k('t'), k('r'), k('d', { ctrl: true }), k('c', { ctrl: true }), k('v', { ctrl: true }), k('a', { ctrl: true }), k('l', { ctrl: true, shift: true })];
    for (const e of blocked) for (const view of ['view', 'edit'] as const) expect(keyAllowed(view, e, false), `${view} ${e.key}`).toBe(false);
    for (const e of [k('a'), k('v'), k('Delete'), k('Enter'), k('z', { ctrl: true })]) expect(keyAllowed('view', e, false), e.key).toBe(false);
  });

  it('passes the allowed letters on a Russian layout by their code', async () => {
    const { keyAllowed } = await import('./keys');
    expect(keyAllowed('edit', k('я', { ctrl: true, code: 'KeyZ' }), false)).toBe(true);
    expect(keyAllowed('edit', k('Я', { meta: true, shift: true, code: 'KeyZ' }), false)).toBe(true);
    expect(keyAllowed('edit', k('ф', { code: 'KeyA' }), false)).toBe(true);
    expect(keyAllowed('edit', k('м', { code: 'KeyV' }), false)).toBe(true);
    expect(keyAllowed('edit', k('л', { ctrl: true, code: 'KeyK' }), false)).toBe(false);
    expect(keyAllowed('edit', k('а', { code: 'KeyF' }), false)).toBe(false);
  });

  it('never lets a Latin letter through by its code on another Latin layout', async () => {
    const { keyAllowed } = await import('./keys');
    expect(keyAllowed('edit', k('k', { code: 'KeyV' }), false)).toBe(false); // Dvorak: the laser tool
    expect(keyAllowed('edit', k('q', { code: 'KeyA' }), false)).toBe(false); // AZERTY: the tool lock
    expect(keyAllowed('edit', k('f', { ctrl: true, code: 'KeyY' }), false)).toBe(false); // Dvorak: search
    expect(keyAllowed('edit', k('a', { code: 'KeyQ' }), false)).toBe(true); // AZERTY `a` is the arrow tool by its key
  });

  it('passes plain characters and editing keys in the label editor, nothing with a modifier but undo and select-all', async () => {
    const { keyAllowed } = await import('./keys');
    for (const e of [k('f'), k('Ж'), k(' '), k('F', { shift: true }), k('Backspace'), k('Enter'), k('Escape'), k('Home'), k('ArrowLeft', { shift: true }), k('z', { meta: true }), k('a', { ctrl: true })])
      expect(keyAllowed('edit', e, true), e.key).toBe(true);
    for (const e of [k('k', { meta: true }), k('s', { ctrl: true }), k('v', { ctrl: true }), k('F1'), k('x', { alt: true })]) expect(keyAllowed('edit', e, true), e.key).toBe(false);
  });
});

// WEB-DIAGRAM FR-DIAGRAM-8 (b) and FR-DIAGRAM-11: the window-level capture listeners that stand in front of the
// package. Registered by module code (this module's `installGuards`, called by asset-path.ts) before Canvas.tsx is
// imported, so before any listener the package registers on `window`. While the focused element is inside a canvas
// container (the element that wraps one Excalidraw mount and nothing else), every paste is stopped, a click on the
// context menu's Paste item is cancelled, and only the ALLOWED_KEYS of the container's view reach the package.

/** The attribute that marks a canvas container; its value is the container's key view. */
export const CANVAS_ATTR = 'data-diagram-canvas';
export type KeyView = 'view' | 'edit';

/** A key combination: `key` (case-insensitive for letters) or `code`; `mod` is Ctrl or Cmd. Alt never passes. */
export interface Combo { key?: string; code?: string; mod?: boolean; shift?: boolean }

const ZOOM: Combo[] = [
  { key: '=', mod: true }, { key: '+', mod: true }, { key: '+', mod: true, shift: true }, { key: '-', mod: true },
  { key: '0', mod: true },
  // Zoom to fit: Shift+1 (its `key` depends on the layout).
  { code: 'Digit1', shift: true },
];
const NAV: Combo[] = [
  { key: 'Tab' }, { key: 'Tab', shift: true }, { key: 'Escape' },
  ...['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].flatMap((key) => [{ key }, { key, shift: true }]),
];

/** Per view, the combinations the view needs (FR-DIAGRAM-11). Everything else is stopped. */
export const ALLOWED_KEYS: Readonly<Record<KeyView, readonly Combo[]>> = {
  view: [...NAV, ...ZOOM],
  edit: [
    ...NAV,
    ...ZOOM,
    // the selection and arrow tools (letters also by `code`, so a Russian layout works)
    { key: 'v' }, { code: 'KeyV' }, { key: '1' }, { key: 'a' }, { code: 'KeyA' }, { key: '5' },
    { key: 'Enter' }, { key: 'Delete' }, { key: 'Backspace' },
    // undo and redo
    { key: 'z', mod: true }, { code: 'KeyZ', mod: true }, { key: 'z', mod: true, shift: true }, { code: 'KeyZ', mod: true, shift: true },
    { key: 'y', mod: true }, { code: 'KeyY', mod: true },
  ],
};

/** In the package's label editor: plain characters and the editing keys pass. */
const EDITING = new Set(['Enter', 'Escape', 'Backspace', 'Delete', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Home', 'End', 'Tab']);

export interface KeyLike { key: string; code: string; ctrlKey: boolean; metaKey: boolean; shiftKey: boolean; altKey: boolean }

const same = (a: string, b: string) => (a.length === 1 && b.length === 1 ? a.toLowerCase() === b.toLowerCase() : a === b);

export const comboMatches = (c: Combo, e: KeyLike): boolean => {
  if (e.altKey) return false;
  const mod = e.ctrlKey || e.metaKey;
  if ((c.mod ?? false) !== mod || (c.shift ?? false) !== e.shiftKey) return false;
  // A `code` combination stands in for a letter on a non-Latin layout only: when the key sends a Latin letter, that
  // letter decides (Dvorak `k` on KeyV is the laser tool, not the selection tool; code review round 2).
  if (c.code !== undefined) return c.code === e.code && !(c.code.startsWith('Key') && /^[a-z]$/i.test(e.key));
  return c.key !== undefined && same(c.key, e.key);
};

/** Whether a key may reach the package: ALLOWED_KEYS of the view, or editing keys inside the label editor. */
export const keyAllowed = (view: KeyView, e: KeyLike, inEditor: boolean): boolean => {
  if (inEditor) {
    const mod = e.ctrlKey || e.metaKey;
    if (!mod && !e.altKey && (e.key.length === 1 || EDITING.has(e.key))) return true;
    if (mod && !e.altKey && ['z', 'a'].includes(e.key.toLowerCase())) return true;
    return false;
  }
  return ALLOWED_KEYS[view].some((c) => comboMatches(c, e));
};

/** The canvas container an event target sits in, or null. */
export const containerOf = (target: EventTarget | null): HTMLElement | null =>
  target instanceof Element ? target.closest<HTMLElement>(`[${CANVAS_ATTR}]`) : null;

const stop = (e: Event) => {
  e.preventDefault();
  e.stopImmediatePropagation();
};

/** The focused element when a paste or key event is dispatched (the event's target, else the active element). */
const focusOf = (e: Event, doc: Document): EventTarget | null => e.target ?? doc.activeElement;

export const onKeyDown = (e: KeyboardEvent): void => {
  const doc = (e.view?.document ?? document) as Document;
  const container = containerOf(focusOf(e, doc));
  if (container === null) return;
  const view = container.getAttribute(CANVAS_ATTR) === 'edit' ? 'edit' : 'view';
  const target = e.target instanceof Element ? e.target : null;
  const inEditor = target !== null && target.matches('textarea.excalidraw-wysiwyg');
  if (!keyAllowed(view, e, inEditor)) stop(e);
};

export const onPaste = (e: Event): void => {
  const doc = e.target instanceof Node ? (e.target.ownerDocument ?? document) : document;
  if (containerOf(focusOf(e, doc)) !== null || containerOf(doc.activeElement) !== null) stop(e);
};

/** The context menu's Paste item (hidden by diagram.css; a click on it is cancelled). */
export const PASTE_ITEM = '.context-menu li[data-testid="paste"]';
export const onMenuClick = (e: Event): void => {
  const t = e.target instanceof Element ? e.target : null;
  if (t !== null && t.closest(PASTE_ITEM) !== null) stop(e);
};

let installed = false;
/** Registers the window capture listeners once per page. */
export const installGuards = (win: Window = window): void => {
  if (installed) return;
  installed = true;
  win.addEventListener('keydown', onKeyDown, true);
  win.addEventListener('paste', onPaste, true);
  for (const type of ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'click'])
    win.addEventListener(type, onMenuClick, true);
};
export const guardsInstalled = (): boolean => installed;

/** FR-DIAGRAM-8 (c): drop and file drag events inside a container never reach the package. */
export const stopDrops = (container: HTMLElement): (() => void) => {
  const halt = (e: Event) => {
    e.preventDefault();
    e.stopPropagation();
  };
  const types = ['drop', 'dragover', 'dragenter'];
  for (const t of types) container.addEventListener(t, halt, true);
  return () => {
    for (const t of types) container.removeEventListener(t, halt, true);
  };
};

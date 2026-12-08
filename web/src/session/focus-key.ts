// WEB-SESSION FR-SESSION-11: the focus boolean and its key. The key is installed by the shell at start (AppRoot), so a
// keypress during load toggles the mode the lesson applies when it mounts. No i18n here: the shell's chunk imports it.
export const FOCUS_KEY = 'reader.session.focus';
/** Dispatched on window when the mode changes; its detail is the new value. */
export const FOCUS_EVENT = 'reader-focus';

export const setFocus = (on: boolean): void => {
  try {
    localStorage.setItem(FOCUS_KEY, String(on));
  } catch {
    // storage refused: the mode still applies for this page
  }
  window.dispatchEvent(new CustomEvent<boolean>(FOCUS_EVENT, { detail: on }));
};

export const readFocus = (): boolean => {
  try {
    return localStorage.getItem(FOCUS_KEY) === 'true';
  } catch {
    return false;
  }
};

const NON_TEXT_INPUTS = new Set(['button', 'checkbox', 'radio', 'submit', 'reset', 'range', 'color', 'file', 'image']);

/** A `textarea`, an `input` that takes typed text, or a contenteditable element (WEB-SESSION FR-SESSION-14's text field). */
export const isTextField = (el: HTMLElement): boolean => {
  if (el.tagName === 'TEXTAREA' || el.isContentEditable) return true;
  return el.tagName === 'INPUT' && !NON_TEXT_INPUTS.has((el as HTMLInputElement).type);
};

/** The menu guard (WEB-NOTEBOOK FR-NOTEBOOK-11): a dialog or a menu has focus, so the key is the dialog's or the menu's. */
const GUARDED_ROLES = '[role="dialog"], [role="menu"], [role="alertdialog"]';

/** Whether a key event toggles focus mode: `f` with no modifier, not in a text field, not in a dialog or a menu, not
 * inside a diagram canvas container (WEB-NOTEBOOK FR-NOTEBOOK-11's guard, `[data-diagram-canvas]`), and not already
 * handled (`defaultPrevented`). */
export const isFocusKey = (event: KeyboardEvent, target: EventTarget | null): boolean => {
  if (event.code !== 'KeyF' || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return false;
  if (event.defaultPrevented) return false;
  // A key typed in a shadow root (the lab's CodeMirror editor) has its event target retargeted to the shadow host, so
  // the first element of the composed path is the one that has focus.
  const origin = event.composedPath()[0];
  if (origin instanceof HTMLElement && isTextField(origin)) return false;
  if (target instanceof HTMLElement) {
    if (isTextField(target)) return false;
    if (target.closest('[data-diagram-canvas]')) return false;
    if (target.closest(GUARDED_ROLES)) return false;
  }
  return true;
};

/** Installs the document's key handler; returns its remover. */
export const installFocusKey = (): (() => void) => {
  const onKey = (event: KeyboardEvent) => {
    if (!isFocusKey(event, event.target)) return;
    event.preventDefault();
    setFocus(!readFocus());
  };
  document.addEventListener('keydown', onKey);
  return () => document.removeEventListener('keydown', onKey);
};

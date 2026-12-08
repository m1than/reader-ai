// WEB-SESSION FR-SESSION-11: focus mode hides the course navigation, the contents list, the home's secondary row and the
// progress links, and keeps the cell, its controls, the session bar and the tutor panel. One boolean under
// `reader.session.focus`; no request and no event.
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { useT } from '../ui/i18n';
import en from './messages.en';

export const FOCUS_KEY = 'reader.session.focus';

export const setFocus = (on: boolean): void => {
  try {
    localStorage.setItem(FOCUS_KEY, String(on));
  } catch {
    // storage refused: the mode still applies for this page
  }
};

export const readFocus = (): boolean => {
  try {
    return localStorage.getItem(FOCUS_KEY) === 'true';
  } catch {
    return false;
  }
};

const NON_TEXT_INPUTS = new Set(['button', 'checkbox', 'radio', 'submit', 'reset', 'range', 'color', 'file', 'image']);

const isTextField = (el: HTMLElement): boolean => {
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
  if (target instanceof HTMLElement) {
    if (isTextField(target)) return false;
    if (target.closest('[data-diagram-canvas]')) return false;
    if (target.closest(GUARDED_ROLES)) return false;
  }
  return true;
};

/** The parts focus mode hides (by the `hidden` attribute, inside the wrapper). */
const HIDDEN = 'nav[aria-label="Course"], nav[aria-label="Lesson contents"], aside[aria-label="Contents"], [data-secondary-row], [data-progress-links]';

export function FocusMode({ focused, children }: { focused: boolean; children: ReactNode }) {
  const t = useT('session', en);
  const [on, setOn] = useState(focused);
  const root = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    for (const el of root.current?.querySelectorAll<HTMLElement>(HIDDEN) ?? []) el.hidden = on;
  });

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!isFocusKey(event, event.target)) return;
      event.preventDefault();
      setOn((v) => !v);
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);

  useEffect(() => setFocus(on), [on]);

  return (
    <div ref={root} data-focus={on ? 'on' : 'off'}>
      <button type="button" aria-pressed={on} onClick={() => setOn((v) => !v)}>
        {t('focus.button')}
      </button>
      {children}
    </div>
  );
}

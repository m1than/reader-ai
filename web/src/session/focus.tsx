// WEB-SESSION FR-SESSION-11: focus mode hides the course navigation, the contents list, the home's secondary row and the
// progress links, and keeps the cell, its controls, the session bar and the tutor panel. One boolean under
// `reader.session.focus`; no request and no event.
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';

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

/** Whether a key event toggles focus mode: `f` with no modifier, not in a text field and not inside a diagram canvas
 * (WEB-NOTEBOOK FR-NOTEBOOK-11's guard, `[data-diagram-canvas]`). */
export const isFocusKey = (event: KeyboardEvent, target: EventTarget | null): boolean => {
  if (event.code !== 'KeyF' || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return false;
  if (target instanceof HTMLElement) {
    if (isTextField(target)) return false;
    if (target.closest('[data-diagram-canvas]')) return false;
  }
  return true;
};

/** The parts focus mode hides (by the `hidden` attribute, inside the wrapper). */
const HIDDEN = 'nav[aria-label="Course"], aside[aria-label="Contents"], [data-secondary-row], [data-progress-links]';

export function FocusMode({ focused, children }: { focused: boolean; children: ReactNode }) {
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
        Focus mode
      </button>
      {children}
    </div>
  );
}

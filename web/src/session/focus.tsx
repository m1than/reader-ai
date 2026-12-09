// WEB-SESSION FR-SESSION-11: focus mode hides the course navigation, the contents list, the home's secondary row and the
// progress links, and keeps the cell, its controls, the session bar and the tutor panel. One boolean under
// `reader.session.focus` (focus-key.ts, which also holds the key); no request and no event.
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { useT } from '../ui/i18n';
import en from './messages.en';
import { FOCUS_EVENT, readFocus, setFocus } from './focus-key';

export { FOCUS_KEY, isFocusKey, readFocus, setFocus } from './focus-key';

/** The parts focus mode hides (by the `hidden` attribute). The header's navigation sits outside the wrapper, so the parts
 * are looked up in the document; leaving the view shows them again. */
const HIDDEN = 'header nav[aria-label="Main"], nav[aria-label="Course"], nav[aria-label="Lesson contents"], aside[aria-label="Contents"], [data-secondary-row], [data-progress-links]';

/** The mode as the page sees it now: the key and the button change it (FOCUS_EVENT). */
export function useFocusOn(): boolean {
  const [on, setOn] = useState(readFocus);
  useEffect(() => {
    const follow = (event: Event) => setOn((event as CustomEvent<boolean>).detail);
    window.addEventListener(FOCUS_EVENT, follow);
    return () => window.removeEventListener(FOCUS_EVENT, follow);
  }, []);
  return on;
}

export function FocusMode({ focused, children }: { focused: boolean; children: ReactNode }) {
  const t = useT('session', en);
  const [on, setOn] = useState(focused);
  const root = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    for (const el of document.querySelectorAll<HTMLElement>(HIDDEN)) el.hidden = on;
  });

  useLayoutEffect(
    () => () => {
      for (const el of document.querySelectorAll<HTMLElement>(HIDDEN)) el.hidden = false;
    },
    [],
  );

  // The key (installed by the shell) and the button both change the one boolean; this view follows it.
  useEffect(() => {
    const follow = (event: Event) => setOn((event as CustomEvent<boolean>).detail);
    window.addEventListener(FOCUS_EVENT, follow);
    return () => window.removeEventListener(FOCUS_EVENT, follow);
  }, []);

  return (
    <div ref={root} data-focus={on ? 'on' : 'off'}>
      <button type="button" aria-pressed={on} onClick={() => setFocus(!on)}>
        {t('focus.button')}
      </button>
      {children}
    </div>
  );
}

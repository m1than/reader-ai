// WEB-SESSION FR-SESSION-14: the page's one first-action measure and the document listeners that drive it. Installed as
// the script loads (main.tsx), like the focus key, so the window counts from page load. This file is in the initial
// chunk and imports no route: the study-action hook (study-action.ts) and the entry post come with the session chunk.
import { isTextField } from './focus-key';
import { createMeasure, type MeasuredEntry } from './measure';

type EntryPost = (entry: MeasuredEntry) => Promise<void>;
let entryPost: EntryPost = async () => undefined;

/** The session module sets the poster of the habit entry (api.ts's route) when its chunk loads. */
export const setEntryPost = (post: EntryPost): void => {
  entryPost = post;
};

export const firstAction = createMeasure({ now: () => performance.now(), post: (entry) => entryPost(entry) });

/** How long a step control's activation stays open when no later (non-step) navigation closes it. */
const ACTIVATION_MS = 1500;
let stepActive = false;
let activationTimer: ReturnType<typeof setTimeout> | undefined;

/** A step control (the home's primary control, the resume link) is being activated: the navigation it causes continues the
 * window, and a session its activation ends restarts the window with the activation counted. */
export const stepControl = (): void => {
  stepActive = true;
  firstAction.stepControl(true);
  clearTimeout(activationTimer);
  activationTimer = setTimeout(() => {
    stepActive = false;
    firstAction.stepControl(false);
  }, ACTIVATION_MS);
};

/** An in-app navigation to another path started (not the first load). The activation stays open until its timer: a session
 * the navigation ends (the home's unmount) restarts the window with the activation counted. */
export const navigated = (): void => {
  // Only the first navigation after the step control is its own: a Back press or any later navigation restarts the window.
  const viaStepControl = stepActive;
  stepActive = false;
  firstAction.navigate({ viaStepControl });
};

/** Listens to pointer clicks, keys and visibility on the document. A click made by the keyboard (`detail` 0) is the key's. */
export const installFirstAction = (): (() => void) => {
  const onClick = (event: MouseEvent) => {
    if (event.detail > 0) firstAction.click();
  };
  const onKey = (event: KeyboardEvent) => {
    if (event.repeat) return;
    // A key typed in a shadow root (the lab's CodeMirror editor) is retargeted to the host: the first element of the composed path has focus.
    const origin = event.composedPath()[0] ?? event.target;
    const inTextField = origin instanceof HTMLElement && isTextField(origin);
    firstAction.key({ key: event.key, code: event.code, inTextField });
  };
  const onVisible = () => {
    if (document.visibilityState === 'visible') firstAction.visible();
  };
  document.addEventListener('click', onClick, true);
  document.addEventListener('keydown', onKey, true);
  document.addEventListener('visibilitychange', onVisible);
  return () => {
    document.removeEventListener('click', onClick, true);
    document.removeEventListener('keydown', onKey, true);
    document.removeEventListener('visibilitychange', onVisible);
  };
};

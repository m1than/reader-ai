// WEB-SESSION FR-SESSION-14: the first-action measurement (NFR-SESSION-1: interactions, NFR-SESSION-2: milliseconds;
// ADR-0010's Easy row, accepted by the owner 2026-12-08). A pure state machine over an injected clock and poster; the
// document listeners and the session hooks that drive it are first-action.ts's.

export interface MeasureKey {
  key: string;
  code: string;
  /** The key went to a `textarea`, a text `input` or a contenteditable element (FR-SESSION-14's text field). */
  inTextField?: boolean;
}

export interface MeasuredEntry {
  session_id: string;
  course_id: string;
  interactions: number;
  elapsed_ms: number;
}

/** The count and window at the moment of an action, taken when the action starts (a later restart does not change it). */
export interface Mark {
  interactions: number;
  windowStart: number;
  at: number;
}

export interface Measure {
  key: (event: MeasureKey) => void;
  click: () => void;
  /** An in-app navigation started. One made through a step control continues the window; any other restarts it. */
  navigate: (options: { viaStepControl: boolean }) => void;
  /** A step control (FR-SESSION-4's primary control, FR-SESSION-5's resume) is being activated (`false`: it is done). */
  stepControl: (active: boolean) => void;
  mark: () => Mark;
  /** The first study action of a session: posts its entry once per session, from `at` when given. */
  studyAction: (session: { session_id: string; course_id: string }, at?: Mark) => void;
  /** The module ends a session: the window restarts (with the activation counted while a step control is active). */
  endSession: () => void;
  /** `document.visibilityState` became `visible`: the window restarts. */
  visible: () => void;
  snapshot: () => { interactions: number; windowStart: number };
}

export interface MeasureDeps {
  now: () => number;
  post: (entry: MeasuredEntry) => Promise<void>;
}

/** SRV-HABIT bounds.interactions_max and bounds.elapsed_ms_max: an entry above either is not posted. */
export const INTERACTIONS_MAX = 1000;
export const ELAPSED_MS_MAX = 3_600_000;

const MODIFIERS = new Set(['Shift', 'Control', 'Alt', 'Meta', 'Tab']);

export const createMeasure = ({ now, post }: MeasureDeps): Measure => {
  // The window starts at page load, `performance.now()` 0.
  let windowStart = 0;
  let interactions = 0;
  let activation = false;
  const done = new Set<string>();
  const restart = (counted: number) => {
    windowStart = now();
    interactions = counted;
  };
  return {
    key({ key, inTextField }) {
      if (MODIFIERS.has(key)) return;
      // A printable character typed into a text field is content; Enter, Backspace, Delete, Escape and arrows are commands.
      if (inTextField === true && key.length === 1) return;
      interactions += 1;
    },
    click() {
      interactions += 1;
    },
    navigate({ viaStepControl }) {
      // A step control's navigation leaves the activation open: the home's unmount ends its session after it, and that end
      // still counts the activation. Any other navigation restarts the window and closes the activation.
      if (!viaStepControl) {
        restart(0);
        activation = false;
      }
    },
    stepControl(active) {
      activation = active;
    },
    mark: () => ({ interactions, windowStart, at: now() }),
    studyAction(session, at) {
      if (done.has(session.session_id)) return;
      done.add(session.session_id);
      const m = at ?? { interactions, windowStart, at: now() };
      const elapsed = Math.round(m.at - m.windowStart);
      if (m.interactions > INTERACTIONS_MAX || elapsed > ELAPSED_MS_MAX || elapsed < 0) return;
      void post({ session_id: session.session_id, course_id: session.course_id, interactions: m.interactions, elapsed_ms: elapsed }).catch(() => undefined);
    },
    endSession() {
      restart(activation ? 1 : 0);
    },
    visible() {
      restart(0);
    },
    snapshot: () => ({ interactions, windowStart }),
  };
};

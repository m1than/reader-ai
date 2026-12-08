// WEB-SESSION FR-SESSION-14: the first-action measurement (NFR-SESSION-1 and NFR-SESSION-2). Blocked: its thresholds are
// ADR-0010's (proposed, open point 1), so the tests that pin them stay skipped (V.web-session-friction). Only the types of
// the measure's surface exist here; the measure itself is not implemented until the owner decides ADR-0010.

export interface MeasureKey {
  key: string;
  code: string;
  inTextField?: boolean;
}

export interface MeasuredEntry {
  session_id: string;
  course_id: string;
  interactions: number;
  elapsed_ms: number;
}

export interface Measure {
  key: (event: MeasureKey) => void;
  click: () => void;
  navigate: (options: { viaStepControl: boolean }) => void;
  studyAction: (session: { session_id: string; course_id: string }) => void;
  endSession: () => void;
  snapshot: () => { interactions: number; windowStart: number };
}

export interface MeasureDeps {
  now: () => number;
  post: (entry: MeasuredEntry) => Promise<void>;
}

export const createMeasure = (_deps: MeasureDeps): Measure => {
  throw new Error('blocked: V.web-session-friction (ADR-0010 thresholds await the owner)');
};

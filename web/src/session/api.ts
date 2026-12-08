// WEB-SESSION FR-SESSION-1: the only place in web/src/session/** that names an API route (INV-SESSION-3). Each function
// is one route, returns the parsed body and throws WEB-UI's ApiError (status, code) on a refusal. A 401 is passed to the
// sign-in navigation of WEB-UI (`onUnauthorized`). `fetch` is read at call time, so a test can stub it.
import { ApiError, SIGN_IN_URL } from '../app/api';

let onUnauthorized: () => void = () => {
  if (typeof window !== 'undefined') window.location.assign(SIGN_IN_URL);
};

/** The 401 handler: the app's shell sets it (WEB-UI sign-in); tests replace it. */
export const setUnauthorizedHandler = (handler: () => void): void => {
  onUnauthorized = handler;
};

// The transport: the shell's fetch (WEB-UI's `http`, injected by AppRoot) when the session pages mount; the global fetch
// otherwise, so a call made without the shell (the module's own tests) reads it at call time.
let transport: typeof fetch | null = null;
export const setTransport = (f: typeof fetch | null): void => {
  transport = f;
};

type Init = { keepalive?: boolean };

const call = async <T>(method: 'GET' | 'POST', path: string, body?: unknown, init: Init = {}): Promise<T> => {
  const request: RequestInit = { method, credentials: 'same-origin' };
  if (body !== undefined) {
    request.body = JSON.stringify(body);
    request.headers = { 'Content-Type': 'application/json' };
  }
  if (init.keepalive) request.keepalive = true;
  let res: Response;
  try {
    res = await (transport ?? fetch)(path, request);
  } catch {
    throw new ApiError(0, 'network');
  }
  if (res.status === 401) {
    onUnauthorized();
    throw new ApiError(401, 'unauthenticated');
  }
  const json = (await res.json().catch(() => null)) as { error?: unknown } | null;
  if (!res.ok) throw new ApiError(res.status, typeof json?.error === 'string' ? json.error : `http_${res.status}`);
  return json as T;
};

// The query of a course's reads. The route paths below hold no spaces inside a template expression, so the surface
// scan of INV-SESSION-3 reads each path whole.
const courseQuery = (courseId: string): string => `?course_id=${encodeURIComponent(courseId)}`;
const segment = (value: string): string => encodeURIComponent(value);

// Learner and session (SRV-LEARNER FR-LEARNER-3, -5, -7, -16).
export type OpenBody = { session_id: string; lesson_id: string } | { session_id: string; route_id: string };
/** What the module learns of its sessions (FR-SESSION-14's measure): a session opened, a session about to end. */
export interface SessionObserver {
  opened?: (body: SessionBody) => void;
  ending?: (sessionId: string) => void;
}
let observer: SessionObserver = {};
export const observeSessions = (next: SessionObserver): void => {
  observer = next;
};
export const openSession = async (body: OpenBody) => {
  const opened = await call<SessionBody>('POST', '/api/learner/sessions', body);
  observer.opened?.(opened);
  return opened;
};
export const endSession = (sessionId: string, init?: Init) => {
  observer.ending?.(sessionId);
  return call<unknown>('POST', `/api/learner/sessions/${segment(sessionId)}/end`, undefined, init);
};
export const postEvents = (body: { events: unknown[] }) => call<{ results: EventResult[] }>('POST', '/api/learner/events', body);
export const getState = (courseId: string) => call<StateBody>('GET', '/api/learner/state' + courseQuery(courseId));
export const getRoutes = (courseId: string) => call<{ routes: RouteRow[] }>('GET', '/api/learner/routes' + courseQuery(courseId));
export const getDiagnoses = (courseId: string) => call<{ diagnoses: unknown[] }>('GET', '/api/learner/diagnoses' + courseQuery(courseId));

// Habit (SRV-HABIT FR-HABIT-2, -4, -7, -8).
export const getHabitPlan = (courseId: string) => call<HabitPlan>('GET', '/api/habit/plan' + courseQuery(courseId));
export const getTracker = (courseId: string, days: number) => call<unknown>('GET', '/api/habit/tracker' + courseQuery(courseId) + `&days=${days}`);
export const getMetrics = (courseId: string) => call<unknown>('GET', '/api/habit/metrics' + courseQuery(courseId));
export const getIntention = (courseId: string) => call<unknown>('GET', '/api/habit/intention' + courseQuery(courseId));
export const putIntention = (body: Record<string, unknown>) => call<unknown>('POST', '/api/habit/intention', body);
export const postEntry = (body: Record<string, unknown>) => call<unknown>('POST', '/api/habit/entries', body);

// Recall (SRV-RECALL FR-RECALL-6).
export const getDue = (courseId: string) => call<DueBody>('GET', '/api/recall/due' + courseQuery(courseId));
export const getCards = (courseId: string) => call<CardsBody>('GET', '/api/recall/cards' + courseQuery(courseId));

// Lessons (read only; SRV-LESSON FR-LESSON-7, -8, -9) and identity (WEB-UI).
export const getLessons = () => call<{ lessons: LessonRow[] }>('GET', '/api/lessons');
const revisions = new Map<string, Promise<RevisionBody>>();
/** A revision is immutable, so its bytes are cached per sha256 (a failed request leaves the cache). */
export const getRevision = (lessonId: string, sha256: string): Promise<RevisionBody> => {
  const key = `${lessonId}/${sha256}`;
  let hit = revisions.get(key);
  if (!hit) {
    hit = call<RevisionBody>('GET', `/api/lessons/${segment(lessonId)}/revisions/${segment(sha256)}`);
    hit.catch(() => revisions.delete(key));
    revisions.set(key, hit);
  }
  return hit;
};
export const getMe = () => call<{ id: string; role: string; display_name: string }>('GET', '/api/me');

// The bodies the module reads. Fields the module does not use are not declared.
export interface SessionBody {
  session_id: string;
  session_kind: string;
  lesson_id: string;
  revision_sha256: string | null;
  diagram_roles: Record<string, string> | null;
  rules_version: number;
  registry_version: number;
  served: ServedRow[];
}
export interface ServedRow {
  serve_id: string;
  lesson_id: string;
  revision_sha256: string;
  cell_id: string;
  item_id: string;
  /** recheck, dispute or review (FR-SESSION-18); the module reads only the first two as checks. */
  served_as: string;
}
export interface EventResult {
  id: string;
  status: 'inserted' | 'duplicate' | 'refused';
  code?: string;
  outcome?: 'correct' | 'wrong' | 'skipped';
  attempt?: number;
  served_as?: string;
}
export interface StateBody {
  concepts?: { concept: string; label: string }[];
}
export interface RouteRow {
  id: string;
  action: string;
  concepts: string[];
  items: { lesson_id: string; revision_sha256: string; cell_id: string; item_id: string }[];
  minutes: number;
  optional: boolean;
  statement_id: string;
  offered_from: string;
}
export interface HabitPlan {
  day: string;
  intention: unknown;
  studied_today: boolean;
  missed_yesterday: boolean;
  plan: 'normal' | 'two_minute';
  minutes: number | null;
  entry: { kind: 'recall'; card: CardRow } | { kind: 'resume' } | { kind: 'review' };
}
export interface CardRow {
  lesson_id: string;
  cell_id: string;
  revision_sha256: string;
  due: string;
  front?: string;
  back?: string;
}
export interface DueBody {
  day: string;
  due_count: number;
  reviewed_today: number;
  cards: CardRow[];
}
export interface CardsBody {
  day: string;
  rated_count: number;
  cards: CardRow[];
}
export interface LessonRow {
  lesson_id: string;
  course_id: string;
  course_title?: string;
  ordinal: number;
  title?: string;
  latest_sha256: string | null;
  skipped?: boolean;
  done?: boolean;
  course_position?: number | null;
}
/** A revision is a notebook; the module reads its cells' ids and `metadata.reader` (the notebook's own fields are WEB-NOTEBOOK's).
 * A graded item carries its answer under `answer` (SRV-LESSON cell.schema.json: graded_item and answer). */
export interface RevisionItem {
  id?: string;
  item_id?: string;
  text?: string;
  answer?: { type?: string; options?: string[]; correct?: number; key?: string; values?: string[]; value?: number; diagram?: string; rel?: string };
}
export interface RevisionBody {
  metadata?: { reader?: { diagrams?: unknown } };
  cells: {
    id?: string;
    cell_id?: string;
    metadata?: { reader?: { kind?: string; items?: RevisionItem[] } & Record<string, unknown> };
  }[];
}

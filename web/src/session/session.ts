// WEB-SESSION FR-SESSION-2 and FR-SESSION-10: one view's lesson session. The view opens it (open), keeps the open body
// (its revision, served list and diagram roles), ends it (end) or lets go of it when the view is left (leave, sent with
// keepalive). A 409 session_ended opens one new session for the same view; any other refusal keeps none. An open still
// in flight is held too: end and leave wait for it and then end it, so a view unmounted while it opens leaks nothing.
import { ApiError } from '../app/api';
import type { SessionBody } from './api';

/** A call's result as the module reads it: the HTTP status and the body (or `{error}` for a refusal). */
export interface Result<T = unknown> {
  status: number;
  body: T | { error: string };
}

export interface SessionCalls {
  openSession: (body: { session_id: string; lesson_id: string } | { session_id: string; route_id: string }) => Promise<Result<unknown>>;
  endSession: (sessionId: string, init?: { keepalive?: boolean }) => Promise<Result>;
}

/** Wraps a route function that throws ApiError into the status-and-body form (network failures are status 0). */
export const statused =
  <A extends unknown[], R>(fn: (...args: A) => Promise<R>) =>
  async (...args: A): Promise<Result<R>> => {
    try {
      return { status: 200, body: await fn(...args) };
    } catch (e) {
      if (e instanceof ApiError) return { status: e.status, body: { error: e.code } };
      throw e;
    }
  };

export const isOk = (r: { status: number }): boolean => r.status >= 200 && r.status < 300;

export interface LessonSessions {
  /** Opens the view's lesson session (no-op while one is held or opening); resolves to its body, or null. */
  open: (lessonId: string) => Promise<SessionBody | null>;
  /** The open session's body, or null (null while it is still opening). */
  current: () => SessionBody | null;
  /** Ends the held session (one argument to the end call) and forgets it, after an open in flight. */
  end: () => Promise<void>;
  /** Ends the held session unless it is on `lessonId` (a session still opening counts by its lesson); true when it ended. */
  endUnless: (lessonId: string) => Promise<boolean>;
  /** Lets go of the view: ends the held session with keepalive and forgets it. */
  leave: () => Promise<void>;
}

export const createLessonSessions = ({ api, newId }: { api: SessionCalls; newId: () => string }): LessonSessions => {
  // `slot` is the held session (its open may be in flight). It is cleared synchronously when the view lets go, so an open
  // that starts afterwards gets a session of its own.
  let slot: Promise<SessionBody | null> | null = null;
  let slotLesson: string | null = null;
  let open: SessionBody | null = null;

  const release = (): Promise<SessionBody | null> | null => {
    const held = slot;
    slot = null;
    slotLesson = null;
    open = null;
    return held;
  };

  const endCall = async (held: Promise<SessionBody | null> | null, keepalive: boolean): Promise<void> => {
    if (held === null) return;
    const body = await held;
    if (body === null) return;
    if (keepalive) await api.endSession(body.session_id, { keepalive: true });
    else await api.endSession(body.session_id);
  };

  const sessions: LessonSessions = {
    open(lessonId) {
      let held = slot;
      if (held === null) {
        const opening = (async (): Promise<SessionBody | null> => {
          let r = await api.openSession({ session_id: newId(), lesson_id: lessonId });
          // 409 session_ended: one new session for the same view (FR-SESSION-2).
          if (r.status === 409) r = await api.openSession({ session_id: newId(), lesson_id: lessonId });
          return isOk(r) ? (r.body as SessionBody) : null;
        })().catch(() => null);
        held = opening;
        slot = opening;
        slotLesson = lessonId;
        void opening.then((body) => {
          if (slot === opening) open = body;
        });
      }
      return held;
    },
    current: () => open,
    async end() {
      await endCall(release(), false);
    },
    async endUnless(lessonId) {
      if (slot === null || slotLesson === lessonId) return false;
      await endCall(release(), false);
      return true;
    },
    async leave() {
      await endCall(release(), true);
    },
  };
  return sessions;
};

// WEB-SESSION FR-SESSION-2 and FR-SESSION-10: one view's lesson session. The view opens it (open), keeps the open body
// (its revision, served list and diagram roles), ends it (end) or lets go of it when the view is left (leave, sent with
// keepalive). A 409 session_ended opens one new session for the same view; any other refusal keeps none.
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
  /** Opens the view's lesson session (no-op while one is open). */
  open: (lessonId: string) => Promise<SessionBody | null>;
  /** The open session's body, or null. */
  current: () => SessionBody | null;
  /** Ends the open session (one argument to the end call) and forgets it. */
  end: () => Promise<void>;
  /** Lets go of the view: ends the open session with keepalive and forgets it. */
  leave: () => Promise<void>;
}

export const createLessonSessions = ({ api, newId }: { api: SessionCalls; newId: () => string }): LessonSessions => {
  let open: SessionBody | null = null;

  const sessions: LessonSessions = {
    async open(lessonId) {
      if (open) return open;
      let r = await api.openSession({ session_id: newId(), lesson_id: lessonId });
      // 409 session_ended: one new session for the same view (FR-SESSION-2).
      if (r.status === 409) r = await api.openSession({ session_id: newId(), lesson_id: lessonId });
      open = isOk(r) ? (r.body as SessionBody) : null;
      return open;
    },
    current: () => open,
    async end() {
      if (!open) return;
      const id = open.session_id;
      open = null;
      await api.endSession(id);
    },
    async leave() {
      if (!open) return;
      const id = open.session_id;
      open = null;
      await api.endSession(id, { keepalive: true });
    },
  };
  return sessions;
};

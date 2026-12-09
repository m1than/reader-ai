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

/** The held sessions' renewers, by session id (FR-SESSION-3: a post refused `session_ended` opens a new session for the
 * view that holds it). A renewer gives the new open body, or null when the id is no longer the view's session. */
const renewers = new Map<string, () => Promise<SessionBody | null>>();

/** Opens a new session in place of the ended one `sessionId`, for the view that holds it; null when no view does. */
export const renewSession = (sessionId: string): Promise<SessionBody | null> => renewers.get(sessionId)?.() ?? Promise.resolve(null);

/**
 * A view that opens its session itself (the route view, which opens by route id) holds a renewal for it: when a post is
 * refused `session_ended`, `open` gives the new session (null when the view no longer holds the ended one, or the open is
 * refused), once however many posts ask, and the new session is held the same way. The one-renewal bound (a fresh session
 * refused again is not renewed) is withRenewal's. The view drops the renewal of its session when it ends it (dropRenewal).
 */
export const holdRenewal = (session: { session_id: string }, open: (ended: string) => Promise<SessionBody | null>): void => {
  const ended = session.session_id;
  let renewing: Promise<SessionBody | null> | null = null;
  renewers.set(ended, () => {
    renewing ??= open(ended).then((next) => {
      if (next === null) renewing = null;
      else {
        holdRenewal(next, open);
        renewers.delete(ended);
      }
      return next;
    });
    return renewing;
  });
};

/** The view ended or let go of its session: a late refusal of one of its posts renews nothing. */
export const dropRenewal = (sessionId: string): void => void renewers.delete(sessionId);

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

export const createLessonSessions = ({
  api,
  newId,
  onRenewed,
}: {
  api: SessionCalls;
  newId: () => string;
  /** Called with the new open body when a session the server ended is replaced (a view that shows the session reads it). */
  onRenewed?: (body: SessionBody) => void;
}): LessonSessions => {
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
    renewers.delete(body.session_id);
    if (keepalive) await api.endSession(body.session_id, { keepalive: true });
    else await api.endSession(body.session_id);
  };

  // The server ended `ended` (a post was refused session_ended): the held session is replaced by a new one for the same
  // lesson, once however many posts ask. A refused open lets the next post ask again.
  const renewer = (ended: SessionBody, lessonId: string) => {
    let renewing: Promise<SessionBody | null> | null = null;
    return (): Promise<SessionBody | null> => {
      renewing ??= (async () => {
        if (open?.session_id !== ended.session_id) return null;
        release();
        const next = await sessions.open(lessonId);
        if (next !== null) {
          onRenewed?.(next);
          renewers.delete(ended.session_id);
        }
        return next;
      })().then((next) => {
        if (next === null) renewing = null;
        return next;
      });
      return renewing;
    };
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
          if (slot !== opening) return;
          open = body;
          if (body !== null) renewers.set(body.session_id, renewer(body, lessonId));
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

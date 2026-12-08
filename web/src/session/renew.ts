// WEB-SESSION FR-SESSION-3: a post refused `session_ended` opens a new session for the view that held it, and the posts
// after it go into the new one. The refused post itself shows its text (FR-SESSION-15); its action is the learner's to
// repeat. A repeat keeps the action's id, so the server's insert-or-ignore (FR-LEARNER-5) still holds.
import type { SessionBody } from './api';
import type { LearnerEvent, Poster } from './events';

/** The event as the new session takes it: its session id, and its serve id only where the new session serves the same item. */
export const rebind = (event: LearnerEvent, body: SessionBody): LearnerEvent => {
  const { serve_id: _old, ...rest } = event;
  const next: LearnerEvent = { ...rest, session_id: body.session_id };
  if (typeof event.serve_id === 'string') {
    const row = body.served.find((s) => s.cell_id === event.cell_id && s.item_id === event.item_id);
    if (row !== undefined) next.serve_id = row.serve_id;
  }
  return next;
};

/** Wraps a poster: after a `session_ended` refusal, `renew(sessionId)` gives the new open body (or null), and every later
 * event of the ended session, or of any session since renewed, is rebound to the newest one. */
export const withRenewal = (base: Poster, renew: (sessionId: string) => Promise<SessionBody | null>): Poster => {
  const successor = new Map<string, SessionBody>();
  // Sessions opened by a renewal that no post has yet been accepted into. One of them refused session_ended is not
  // renewed again: a server that refuses a fresh session would otherwise be asked for a new one without end.
  const unproven = new Set<string>();
  return {
    async post(event) {
      const next = successor.get(event.session_id);
      const sent = next === undefined ? event : rebind(event, next);
      const result = await base.post(sent);
      if (result.status === 'inserted' || result.status === 'duplicate') unproven.delete(sent.session_id);
      if (result.status === 'refused' && result.code === 'session_ended' && !unproven.has(sent.session_id)) {
        const body = await renew(sent.session_id);
        if (body !== null) {
          unproven.add(body.session_id);
          successor.set(event.session_id, body);
          successor.set(sent.session_id, body);
        }
      }
      return result;
    },
  };
};

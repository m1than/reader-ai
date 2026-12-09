// WEB-SESSION FR-SESSION-2: a page that is left (a reload, a closed tab) ends the sessions its views hold, with the
// keepalive end call, on `pagehide` and after the queued posts have their results (an end sent first would refuse
// the answers still in flight, session_ended). `beforeunload` is not used: the learner may answer its "stay on page"
// prompt (FR-SESSION-15), and the page is then still live. A page whose posts never settle keeps its session for
// SRV-LEARNER's idle sweep (FR-LEARNER-8).
import { useEffect, useRef } from 'react';
import { flushPosts } from './post';
import type { LessonSessions } from './session';

/** Ends the sessions of a view once the posts so far have their results. */
export const leaveAfterFlush = (leave: () => void | Promise<void>): Promise<void> => flushPosts().then(leave);

/** A page restored from the back-forward cache keeps the state it had when `pagehide` ended its sessions, so the view
 * would post into an ended session. The page loads again instead, and its views open their sessions anew. */
export const reloadPage = (): void => window.location.reload();

/** Calls `restored` when the page is shown again from the back-forward cache (`pageshow` with `persisted`). */
export function useRestored(restored: () => void = reloadPage): void {
  const latest = useRef(restored);
  latest.current = restored;
  useEffect(() => {
    const onPageShow = (event: PageTransitionEvent) => {
      if (event.persisted) latest.current();
    };
    window.addEventListener('pageshow', onPageShow);
    return () => window.removeEventListener('pageshow', onPageShow);
  }, []);
}

/** Runs `leave` on `pagehide`, after the queued posts; `leave` is read through a ref, so it may change between renders.
 * A page restored from the back-forward cache loads again (`restored`, by default `reloadPage`). */
export function usePageHide(leave: () => void | Promise<void>, restored?: () => void): void {
  const latest = useRef(leave);
  latest.current = leave;
  useEffect(() => {
    const onPageHide = () => void leaveAfterFlush(() => latest.current());
    window.addEventListener('pagehide', onPageHide);
    return () => window.removeEventListener('pagehide', onPageHide);
  }, []);
  useRestored(restored);
}

/** The pagehide end of a view that holds one LessonSessions. */
export const usePageHideLeave = (sessions: LessonSessions): void => usePageHide(() => sessions.leave());

// WEB-SESSION FR-SESSION-10: session close. Close sends the queued posts first, then ends the session; before that it lists
// the unanswered served checks ("Answer now" or "Close anyway"). The summary shows only what the client counted from its
// own post results and the home's last read. A view left without Close sends the end with keepalive and shows no summary.
import { useEffect, useRef, useState } from 'react';
import { useT } from '../ui/i18n';
import en from './messages.en';

export interface SessionCounts {
  /** Answers counted on attempt 1 (outcome correct or wrong). */
  answers: number;
  /** Recall ratings of the session. */
  ratings: number;
  /** Ratings other than `again` over all ratings, or null with none. */
  accuracy: number | null;
  /** Cells with a study action. */
  cells: number;
  /** Whether today's study is recorded (the home's `plan.studied_today`). */
  studiedToday: boolean;
}

export interface CloseProps {
  sessionId: string;
  /** Sends every queued post (FR-SESSION-15) before the end call. */
  flush: () => Promise<void>;
  endSession: (sessionId: string, init?: { keepalive?: boolean }) => Promise<unknown>;
  counts: SessionCounts;
  unanswered: readonly { serve_id: string; item_id: string }[];
  /** Called once the close is under way (the owning page stops showing its study controls). */
  onClosed?: (() => void) | undefined;
}

export function CloseSession({ sessionId, flush, endSession, counts, unanswered, onClosed }: CloseProps) {
  const t = useT('session', en);
  const [asking, setAsking] = useState(false);
  const [closed, setClosed] = useState(false);
  const ended = useRef(false);
  const summary = useRef<HTMLHeadingElement>(null);

  // Leaving the view without Close: the end is sent with keepalive, no summary.
  useEffect(
    () => () => {
      if (ended.current) return;
      ended.current = true;
      void endSession(sessionId, { keepalive: true });
    },
    [endSession, sessionId],
  );

  useEffect(() => {
    if (closed) summary.current?.focus();
  }, [closed]);

  // The summary shows at once; the queue is flushed, then the end is sent (200 and 404 session_unknown both close it).
  const closeNow = () => {
    ended.current = true;
    setClosed(true);
    onClosed?.();
    void (async () => {
      await flush();
      await endSession(sessionId);
    })();
  };

  if (closed) {
    return (
      <section aria-labelledby="summary-title">
        <h2 id="summary-title" tabIndex={-1} ref={summary}>
          {t('close.summary')}
        </h2>
        <p>{t('close.answers', { answers: counts.answers })}</p>
        <p>{t('close.ratings', { ratings: counts.ratings })}</p>
        {counts.accuracy === null ? null : <p>{t('close.accuracy', { percent: Math.round(counts.accuracy * 100) })}</p>}
        <p>{t('close.cells', { cells: counts.cells })}</p>
        {counts.studiedToday ? <p>{t('close.studied_today')}</p> : null}
      </section>
    );
  }

  if (asking) {
    return (
      <section aria-labelledby="unanswered-title">
        <h2 id="unanswered-title">{t('close.unanswered')}</h2>
        <ul>
          {unanswered.map((u) => (
            <li key={u.serve_id}>{u.item_id}</li>
          ))}
        </ul>
        <button type="button" onClick={() => setAsking(false)}>
          {t('close.answer_now')}
        </button>
        <button type="button" onClick={() => void closeNow()}>
          {t('close.anyway')}
        </button>
      </section>
    );
  }

  return (
    <button
      type="button"
      onClick={() => {
        if (unanswered.length > 0) setAsking(true);
        else void closeNow();
      }}
    >
      {t('close.button')}
    </button>
  );
}

// WEB-SESSION FR-SESSION-9: statements, disputes and declines. Each opens its own lesson session at the click (SRV-LEARNER
// requires an open session for both kinds): a dispute on the course's first published lesson, a decline on the route's
// first item's lesson. After the post the session's served checks show, with "Not now", which ends the session. The
// dispute's session is ended when the dialog unmounts too (FR-SESSION-2).
import { useEffect, useMemo, useRef, useState } from 'react';
import { useT } from '../ui/i18n';
import * as sapi from './api';
import type { OpenBody, ServedRow, SessionBody } from './api';
import { checksOf, ServedChecks, type RevisionSource } from './checks';
import { buildEvent, type LearnerEvent, type PostReply } from './events';
import en from './messages.en';
import { usePageHideLeave } from './leave';
import { poster } from './post';
import { createLessonSessions, statused } from './session';

export const REASON_MAX = 500;
/** Text length as the server counts it: Unicode code points. */
const codePoints = (s: string): number => [...s].length;

export interface DisputeApi {
  openSession: (body: OpenBody) => Promise<SessionBody>;
  postEvent: (event: LearnerEvent) => Promise<PostReply>;
  endSession: (sessionId: string, init?: { keepalive?: boolean }) => Promise<unknown>;
  revision?: RevisionSource;
}

/** The progress page's and the route view's calls: api.ts with the module's poster. */
export const disputeApi: DisputeApi = {
  openSession: sapi.openSession,
  postEvent: poster.post,
  endSession: sapi.endSession,
  revision: sapi.getRevision,
};

export interface Statement {
  statement_id: string;
  text: string;
  concept: string;
  disputed: boolean;
  /** When the statement was made (SRV-LEARNER diagnoses.created_at); the progress page lists the newest first. */
  created_at?: string | undefined;
}

/** A decline (FR-SESSION-9): opens a lesson session on the route's first item's lesson, then posts `decline`. The
 * caller shows the session's served checks and ends the session (the route view does). */
export const declineRoute = async ({
  route,
  api,
}: {
  route: { route_id: string; items: readonly { lesson_id: string }[] };
  api: Pick<DisputeApi, 'openSession' | 'postEvent'>;
}): Promise<SessionBody | null> => {
  const first = route.items[0];
  if (first === undefined) return null;
  const opened = await api.openSession({ session_id: crypto.randomUUID(), lesson_id: first.lesson_id });
  await api.postEvent(buildEvent('decline', { session_id: opened.session_id, route_id: route.route_id }));
  return opened;
};

export function DisputeDialog({
  statement,
  api,
  firstLesson,
  onClose,
  onDisputed,
}: {
  statement: Statement;
  api: DisputeApi;
  /** The course's first published lesson in ordinal order: the dispute's session lesson. */
  firstLesson?: string | undefined;
  onClose: () => void;
  onDisputed?: ((statement: Statement) => void) | undefined;
}) {
  const t = useT('session', en);
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState('');
  const [served, setServed] = useState<ServedRow[] | null>(null);
  const [sessionId, setSessionId] = useState('');
  const sessions = useMemo(
    () =>
      createLessonSessions({
        api: { openSession: statused(api.openSession), endSession: statused(api.endSession) },
        newId: () => crypto.randomUUID(),
      }),
    [api],
  );
  // Leaving the progress page with the dialog open ends the dispute's session (an open in flight included).
  useEffect(() => () => void sessions.leave(), [sessions]);
  usePageHideLeave(sessions);

  // A disputed statement reads as disputed; the dialog this visit opened stays until Not now (its served checks show there).
  if (statement.disputed && !open) {
    return (
      <p>
        <span>{statement.text}</span> <span className="muted">{t('dispute.disputed')}</span>
      </p>
    );
  }

  const startDispute = () => {
    setOpen(true);
    if (firstLesson === undefined) return;
    void sessions.open(firstLesson).then((body) => {
      if (body === null) return;
      setSessionId(body.session_id);
      setServed(body.served);
    });
  };

  // Send is disabled while its post runs: a second click posted a second dispute.
  const [posting, setPosting] = useState(false);
  const send = async () => {
    if (posting || codePoints(reason) > REASON_MAX || firstLesson === undefined) return;
    setPosting(true);
    try {
      const body = await sessions.open(firstLesson);
      if (body === null) return;
      const event = buildEvent('dispute', {
        session_id: body.session_id,
        statement_id: statement.statement_id,
        ...(reason.trim() === '' ? {} : { reason }),
      });
      await api.postEvent(event);
      setSessionId(body.session_id);
      setServed(body.served);
      onDisputed?.({ ...statement, disputed: true });
    } finally {
      setPosting(false);
    }
  };

  const notNow = () => {
    void sessions.end();
    setOpen(false);
    onClose();
  };

  return (
    <section aria-label={statement.text}>
      <p>{statement.text}</p>
      {open ? null : (
        <button type="button" onClick={startDispute}>
          {t('dispute.open')}
        </button>
      )}
      {open ? (
        <div>
          <label>
            {t('dispute.reason')}
            <textarea value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          <button type="button" onClick={() => void send()} disabled={posting || codePoints(reason) > REASON_MAX}>
            {t('dispute.send')}
          </button>
          <button type="button" onClick={notNow}>
            {t('dispute.not_now')}
          </button>
          {served !== null ? <ServedChecks checks={checksOf({ served })} session_id={sessionId} postEvent={api.postEvent} revision={api.revision} /> : null}
        </div>
      ) : null}
    </section>
  );
}

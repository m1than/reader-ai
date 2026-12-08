// WEB-SESSION FR-SESSION-9: statements, disputes and declines. Each opens its own lesson session at the click (SRV-LEARNER
// requires an open session for both kinds): a dispute on the course's first published lesson, a decline on the route's
// first item's lesson. After the post the session's served checks show, with "Not now", which ends the session.
import { useRef, useState } from 'react';
import { useT } from '../ui/i18n';
import type { OpenBody, ServedRow, SessionBody } from './api';
import { checksOf, ServedChecks, type RevisionSource } from './checks';
import { buildEvent, type LearnerEvent, type PostReply } from './events';
import en from './messages.en';

export const REASON_MAX = 500;
/** Text length as the server counts it: Unicode code points. */
const codePoints = (s: string): number => [...s].length;

export interface DisputeApi {
  openSession: (body: OpenBody) => Promise<SessionBody>;
  postEvent: (event: LearnerEvent) => Promise<PostReply>;
  endSession?: (sessionId: string) => Promise<unknown>;
  revision?: RevisionSource;
}

export interface Statement {
  statement_id: string;
  text: string;
  concept: string;
  disputed: boolean;
}

/** A decline (FR-SESSION-9): opens a lesson session on the route's first item's lesson, then posts `decline`. */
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
  const session = useRef<{ id: string | null; opened: Promise<SessionBody> | null }>({ id: null, opened: null });

  if (statement.disputed) {
    return (
      <p>
        <span>{statement.text}</span>
      </p>
    );
  }

  const startDispute = () => {
    setOpen(true);
    if (firstLesson !== undefined && session.current.opened === null) {
      const opened = api.openSession({ session_id: crypto.randomUUID(), lesson_id: firstLesson });
      session.current.opened = opened;
      void opened.then((body) => {
        session.current.id = body.session_id;
        setServed(body.served);
      });
    }
  };

  const send = async () => {
    const opened = session.current.opened;
    if (codePoints(reason) > REASON_MAX || opened === null) return;
    const body = await opened;
    const event = buildEvent('dispute', {
      session_id: body.session_id,
      statement_id: statement.statement_id,
      ...(reason.trim() === '' ? {} : { reason }),
    });
    await api.postEvent(event);
    setServed(body.served);
    onDisputed?.({ ...statement, disputed: true });
  };

  const notNow = () => {
    const id = session.current.id;
    if (id !== null) void api.endSession?.(id);
    else void session.current.opened?.then((body) => api.endSession?.(body.session_id));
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
          <button type="button" onClick={() => void send()} disabled={codePoints(reason) > REASON_MAX}>
            {t('dispute.send')}
          </button>
          <button type="button" onClick={notNow}>
            {t('dispute.not_now')}
          </button>
          {served !== null ? <ServedChecks checks={checksOf({ served })} session_id={session.current.id ?? ''} postEvent={api.postEvent} revision={api.revision} /> : null}
        </div>
      ) : null}
    </section>
  );
}

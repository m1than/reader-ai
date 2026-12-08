// WEB-SESSION FR-SESSION-18: the served checks of a session, its re-checks and dispute items (`served_as` recheck and
// dispute), shown first, each from its own revision with the answer control (WEB-NOTEBOOK FR-NOTEBOOK-14). `review`
// entries are the review view's own items, not checks.
import { useEffect, useState } from 'react';
import { AnswerItem, type GradedItem, type Outcome } from '../notebook/answer-controls';
import { useT } from '../ui/i18n';
import type { RevisionBody, ServedRow } from './api';
import { itemOf } from './cells';
import type { LearnerEvent, PostReply } from './events';
import en from './messages.en';

export type Check = Pick<ServedRow, 'serve_id' | 'lesson_id' | 'revision_sha256' | 'cell_id' | 'item_id' | 'served_as'> & { type?: string | undefined };

/** The served checks of an open body, in served order (VEC-SESSION-3). */
export const checksOf = (body: { served?: readonly Check[] } | null | undefined): Check[] =>
  (body?.served ?? []).filter((s) => s.served_as === 'recheck' || s.served_as === 'dispute');

/** Loads a revision (api.ts getRevision, or a test double); absent, the item renders from its served type alone. */
export type RevisionSource = (lessonId: string, sha256: string) => Promise<RevisionBody>;

/** One check: its item from its own revision, with its serve id on the answer. */
export function CheckItem({
  check,
  session,
  postEvent,
  revision,
  autoFocus,
  onOutcome,
}: {
  check: Check;
  session: { session_id: string } | null;
  postEvent: (event: LearnerEvent) => Promise<PostReply>;
  revision?: RevisionSource | undefined;
  autoFocus?: boolean | undefined;
  onOutcome?: ((outcome: Outcome) => void) | undefined;
}) {
  const [loaded, setLoaded] = useState<GradedItem | null>(null);
  useEffect(() => {
    if (!revision) return;
    let alive = true;
    revision(check.lesson_id, check.revision_sha256)
      .then((body) => {
        const item = itemOf(body, check.cell_id, check.item_id);
        if (item && alive) setLoaded(item);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [revision, check.lesson_id, check.revision_sha256, check.cell_id, check.item_id]);
  const item: GradedItem = loaded ?? { item_id: check.item_id, type: (check.type ?? 'exact') as GradedItem['type'], text: '' };
  return (
    <AnswerItem
      revision={check.revision_sha256}
      cellId={check.cell_id}
      serveId={check.serve_id}
      session={session}
      item={item}
      postEvent={postEvent}
      autoFocus={autoFocus}
      onOutcome={onOutcome}
    />
  );
}

export function ServedChecks({
  checks,
  session_id,
  postEvent,
  bar = false,
  revision,
}: {
  checks: Check[];
  session_id: string;
  postEvent: (event: LearnerEvent) => Promise<PostReply>;
  /** The session bar's form: a count of the unanswered checks, linking to the block. */
  bar?: boolean | undefined;
  revision?: RevisionSource | undefined;
  /** Accepted for the review view's call; a check never opens a session of its own. */
  openSession?: unknown;
}) {
  const t = useT('session', en);
  if (checks.length === 0) return null;
  const session = { session_id };
  return (
    <section aria-labelledby="checks-title" className="served-checks">
      <h2 id="checks-title">{t('checks.title')}</h2>
      {bar ? <a href="#checks-title">{t('checks.bar', { count: checks.length })}</a> : null}
      {checks.map((check) => (
        <CheckItem key={check.serve_id} check={check} session={session} postEvent={postEvent} revision={revision} />
      ))}
    </section>
  );
}

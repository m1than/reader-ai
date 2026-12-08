// WEB-SESSION FR-SESSION-18: the served checks of a session, its re-checks and dispute items (`served_as` recheck and
// dispute), shown first, each from its own revision with the answer control (WEB-NOTEBOOK FR-NOTEBOOK-14). `review`
// entries are the review view's own items, not checks.
import { useEffect, useState } from 'react';
import { AnswerItem, type GradedItem, type Outcome } from '../notebook/answer-controls';
import { useT } from '../ui/i18n';
import type { RevisionBody, ServedRow } from './api';
import { diagramsOf, itemOf, rawItemOf } from './cells';
import type { Outcome as GraphOutcome } from '../diagram/diff';
import { GraphAnswer, type GraphItem } from '../diagram/GraphAnswer';
import type { Pair } from '../diagram/spec';
import { lessonLang } from '../notebook/lang';
import { diagramLang, graphOutcome, specOf } from '../notebook/diagram-slot';
import { buildEvent, type LearnerEvent, type PostReply } from './events';
import en from './messages.en';

export type Check = Pick<ServedRow, 'serve_id' | 'lesson_id' | 'revision_sha256' | 'cell_id' | 'item_id' | 'served_as'>;

/** The served checks of an open body, in served order (VEC-SESSION-3). */
export const checksOf = (body: { served?: readonly Check[] } | null | undefined): Check[] =>
  (body?.served ?? []).filter((s) => s.served_as === 'recheck' || s.served_as === 'dispute');

/** Loads a revision (api.ts getRevision, or a test double); absent, the item renders from its served type alone. */
export type RevisionSource = (lessonId: string, sha256: string) => Promise<RevisionBody>;

/** One check: its item from its own revision, with its serve id on the answer. `type` is the answer type the caller read
 * from the revision already (it shapes the first render, before the revision loads); absent, the item is `exact` until then. */
export function CheckItem({
  check,
  session,
  postEvent,
  revision,
  type,
  autoFocus,
  onOutcome,
}: {
  check: Check;
  session: { session_id: string } | null;
  postEvent: (event: LearnerEvent) => Promise<PostReply>;
  revision?: RevisionSource | undefined;
  type?: string | undefined;
  autoFocus?: boolean | undefined;
  onOutcome?: ((outcome: Outcome) => void) | undefined;
}) {
  const [loaded, setLoaded] = useState<GradedItem | null>(null);
  // A graph item (WEB-NOTEBOOK FR-NOTEBOOK-17) is read from its revision with the notebook's diagram specs; AnswerItem has no graph branch.
  const [graph, setGraph] = useState<{ item: GraphItem; spec: unknown; lang: 'en' | 'ru' } | null>(null);
  useEffect(() => {
    if (!revision) return;
    let alive = true;
    revision(check.lesson_id, check.revision_sha256)
      .then((body) => {
        if (!alive) return;
        const raw = rawItemOf(body, check.cell_id, check.item_id);
        if (raw?.answer?.type === 'graph') {
          const item: GraphItem = {
            cell_id: check.cell_id,
            item_id: check.item_id,
            answer: { type: 'graph', diagram: raw.answer.diagram as string, rel: raw.answer.rel as GraphItem['answer']['rel'] },
          };
          setGraph({ item, spec: specOf(diagramsOf(body), item.answer.diagram), lang: diagramLang(lessonLang(body as unknown as Parameters<typeof lessonLang>[0])) });
          return;
        }
        const item = itemOf(body, check.cell_id, check.item_id);
        if (item) setLoaded(item);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [revision, check.lesson_id, check.revision_sha256, check.cell_id, check.item_id]);
  if (graph !== null || (type === 'graph' && loaded === null)) {
    // The graph control posts the pairs as the answer's response and reads the server's outcome; before the revision loads
    // there is nothing to render (the item's type is already known to be graph).
    if (graph === null || session === null) return null;
    const submit = async (pairs: Pair[]): Promise<GraphOutcome> => {
      const reply = await postEvent(
        buildEvent('answer', { session_id: session.session_id, cell_id: graph.item.cell_id, item_id: graph.item.item_id, response: pairs, serve_id: check.serve_id }),
      );
      if (reply.status !== 'inserted' && reply.status !== 'duplicate') {
        // As AnswerItem reports it: a refused or a not-sent answer is an outcome of the attempt, not an answer.
        onOutcome?.(reply.status === 'refused' ? 'refused' : 'failed');
        throw new Error(reply.status);
      }
      const server = (reply.outcome ?? 'skipped') as 'correct' | 'wrong' | 'skipped';
      onOutcome?.(server);
      return graphOutcome(server);
    };
    return <GraphAnswer item={graph.item} spec={graph.spec} lang={graph.lang} submit={submit} />;
  }
  const item: GradedItem = loaded ?? { item_id: check.item_id, type: (type ?? 'exact') as GradedItem['type'], text: '' };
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

/** The served checks of one session, one at a time in served order. An attempt's outcome (correct, wrong or skipped) takes
 * the check out of the unanswered count; "Next" after the outcome brings the next check. A check never opens a session:
 * its answers post into `session_id`. */
export function ServedChecks({
  checks,
  session_id,
  postEvent,
  bar = false,
  revision,
  onAnswered,
}: {
  checks: Check[];
  session_id: string;
  postEvent: (event: LearnerEvent) => Promise<PostReply>;
  /** The session bar's form: a count of the unanswered checks, linking to the block. */
  bar?: boolean | undefined;
  revision?: RevisionSource | undefined;
  /** Called with each check's outcome once it is known (Close counts the answers and lists the unanswered). */
  onAnswered?: ((serveId: string, outcome: Outcome) => void) | undefined;
}) {
  const t = useT('session', en);
  const [position, setPosition] = useState(0);
  const [answered, setAnswered] = useState<readonly string[]>([]);
  if (checks.length === 0) return null;
  const unanswered = checks.filter((c) => !answered.includes(c.serve_id)).length;
  const current = checks[position];
  const session = { session_id };
  return (
    <section aria-labelledby="checks-title" className="served-checks">
      <h2 id="checks-title">{t('checks.title')}</h2>
      {bar ? (
        <a href="#checks-title" aria-label={t('checks.bar_name', { count: unanswered })}>
          {t('checks.bar', { count: unanswered })}
        </a>
      ) : null}
      {current !== undefined ? (
        <>
          <CheckItem
            key={current.serve_id}
            check={current}
            session={session}
            postEvent={postEvent}
            revision={revision}
            onOutcome={(next) => {
              if (next === 'refused' || next === 'failed') return;
              setAnswered((a) => [...a, current.serve_id]);
              onAnswered?.(current.serve_id, next);
            }}
          />
          {answered.includes(current.serve_id) ? (
            <button type="button" onClick={() => setPosition((p) => p + 1)}>
              {t('review.next')}
            </button>
          ) : null}
        </>
      ) : null}
    </section>
  );
}

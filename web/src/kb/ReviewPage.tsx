// WEB-KB FR-KBUI-8: the review queue (`/knowledge/review`). Accept and Reject are one POST each, sent on the click with {}
// (INV-KBUI-3); the row's buttons are disabled while its request runs. A decision invalidates every knowledge-base query,
// announces its result and moves focus to the next row's Accept button, or to the heading when the queue is empty.
import { Button } from '@acme/ui/button';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type RefObject } from 'react';
import { ApiError } from '../app/api';
import { useT } from '../ui/i18n';
import { KNOWLEDGE_KEY, type KbFindingRow, type KbReview } from './knowledge-api';
import { FindingFacts, KnowledgeNav, Loading, generic, kindWord, useKnowledgeApi, type KnowledgeT } from './knowledge-parts';
import en from './messages.en';

type Decision = { id: string; action: 'accept' | 'reject' };
type Focus = { index: number } | null;

export function ReviewPage() {
  const t = useT('kb', en);
  const api = useKnowledgeApi();
  const client = useQueryClient();
  const q = useQuery({ queryKey: [...KNOWLEDGE_KEY, 'review'], queryFn: () => api.review() });
  const [announcement, setAnnouncement] = useState('');
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({});
  const [focus, setFocus] = useState<Focus>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const listRef = useRef<HTMLUListElement>(null);

  const decide = useMutation({
    mutationFn: ({ id, action }: Decision) => (action === 'accept' ? api.accept(id) : api.reject(id)),
    // The invalidation is awaited, so `isPending` clears only once the queue holds the decision (the focus follows it).
    onSuccess: async (_body, { action }) => {
      setRowErrors({});
      setAnnouncement(t(action === 'accept' ? 'review.accepted' : 'review.rejected'));
      await client.invalidateQueries({ queryKey: KNOWLEDGE_KEY });
    },
    onError: async (error, { id }) => {
      setFocus(null);
      if (error instanceof ApiError && (error.status === 409 || error.status === 404)) {
        setAnnouncement(t('review.gone'));
        await client.invalidateQueries({ queryKey: [...KNOWLEDGE_KEY, 'review'] });
        return;
      }
      if (error instanceof ApiError && error.status === 401) return;
      setRowErrors((now) => ({ ...now, [id]: generic(t, error instanceof ApiError ? error.status : 0) ?? '' }));
    },
  });

  // After a decision the queue refetches: focus the row that took the removed row's place, or the heading when empty.
  useEffect(() => {
    if (!focus || !q.data || decide.isPending) return;
    const rows = listRef.current ? [...listRef.current.querySelectorAll<HTMLButtonElement>('[data-accept]')] : [];
    setFocus(null);
    if (rows.length === 0) {
      headingRef.current?.focus();
      return;
    }
    rows[Math.min(focus.index, rows.length - 1)]?.focus();
  }, [focus, q.data, decide.isPending]);

  const act = (index: number, row: KbFindingRow, action: 'accept' | 'reject') => {
    setRowErrors({});
    setFocus({ index });
    decide.mutate({ id: row.id, action });
  };

  return (
    <section className="kb knowledge">
      <h1>{t('review.title')}</h1>
      <p>{t('review.lead')}</p>
      <KnowledgeNav current="review" />
      {q.isPending ? <Loading label={t('review.loading')} /> : null}
      {q.isError ? (
        <div>
          {q.error instanceof ApiError && generic(t, q.error.status) ? <p>{generic(t, q.error.status)}</p> : null}
          <button type="button" className="btn" onClick={() => void q.refetch()}>
            {t('retry')}
          </button>
        </div>
      ) : null}
      {q.data ? (
        <Queue
          body={q.data}
          t={t}
          headingRef={headingRef}
          listRef={listRef}
          busy={decide.isPending ? decide.variables : undefined}
          rowErrors={rowErrors}
          onDecide={act}
        />
      ) : null}
      {/* The live region exists before its text changes (a CSS `:empty` rule hides it), once the queue has loaded. */}
      {q.isPending ? null : (
        <p role="status" className="kb-announce">
          {announcement}
        </p>
      )}
    </section>
  );
}

function Queue({
  body,
  t,
  headingRef,
  listRef,
  busy,
  rowErrors,
  onDecide,
}: {
  body: KbReview;
  t: KnowledgeT;
  headingRef: RefObject<HTMLHeadingElement | null>;
  listRef: RefObject<HTMLUListElement | null>;
  busy: Decision | undefined;
  rowErrors: Record<string, string>;
  onDecide: (index: number, row: KbFindingRow, action: 'accept' | 'reject') => void;
}) {
  return (
    <>
      <h2 ref={headingRef} tabIndex={-1}>
        {t('review.waiting')}
      </h2>
      {body.proposed.length === 0 ? <p>{t('review.empty')}</p> : null}
      <ul role="list" aria-label={t('review.waiting')} className="kb-list" ref={listRef}>
        {body.proposed.map((row, index) => {
          const n = index + 1;
          // While any decision runs, no row's buttons send another (INV-KBUI-3): the busy row and the others are disabled.
          const rowBusy = busy !== undefined;
          return (
            <li key={row.id} className="kb-row">
              <FindingFacts finding={row} t={t} />
              <span>{t.enum('author', row.author)}</span>{' '}
              {row.sectors.map((s) => (
                <code key={s}>{s}</code>
              ))}
              <div className="state-actions">
                {/* The name is the visible verb and the row's kind and position, read as one text. */}
                <Button data-accept="" size="sm" disabled={rowBusy} onClick={() => onDecide(index, row, 'accept')}>
                  {t('review.accept_label')} <span className="visually-hidden">{t('review.row', { kind: kindWord(t, row.kind), n })}</span>
                </Button>
                <Button
                  variant="outline"
                  color="danger"
                  size="sm"
                  disabled={rowBusy}
                  onClick={() => onDecide(index, row, 'reject')}
                >
                  {t('review.reject_label')} <span className="visually-hidden">{t('review.row', { kind: kindWord(t, row.kind), n })}</span>
                </Button>
              </div>
              {rowErrors[row.id] ? <p>{rowErrors[row.id]}</p> : null}
            </li>
          );
        })}
      </ul>
      {body.proposed_total > body.proposed.length ? (
        <p>{t('review.showing', { shown: body.proposed.length, total: body.proposed_total, count: body.proposed_total })}</p>
      ) : null}
      {body.orphaned_total > 0 ? (
        <section aria-label={t('review.orphaned')}>
          <h2>{t('review.orphaned')}</h2>
          <p>{t('review.orphaned.lead')}</p>
          <ul role="list" aria-label={t('review.orphaned')} className="kb-list">
            {body.orphaned.map((row) => (
              <li key={row.id} className="kb-row">
                <FindingFacts finding={row} t={t} />
              </li>
            ))}
          </ul>
          {body.orphaned_total > body.orphaned.length ? (
            <p>{t('review.showing', { shown: body.orphaned.length, total: body.orphaned_total, count: body.orphaned_total })}</p>
          ) : null}
        </section>
      ) : null}
    </>
  );
}

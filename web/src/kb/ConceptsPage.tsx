// WEB-KB FR-KBUI-1..3: the owner's G2 review of concept batches. The list of proposed batches; a batch's details
// (concepts, aliases, prerequisites, what approval would not apply) load on Review; Approve and Reject appear with
// the details. Every change is one click on the batch's own button (INV-KBUI-1); book and model text reaches the DOM
// as text only (INV-KBUI-2). Messages come from this area's catalogue, never from a server response.
import { Button } from '@acme/ui/button';
import { Skeleton } from '@acme/ui/skeleton';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import { ApiError } from '../app/api';
import { useServices } from '../app/context';
import { relativeTime } from '../accounts/SignupsPage';
import { interleave, textLang, useLocale, useT, type T } from '../ui/i18n';
import { KB_KEY, createKbApi, type KbApi, type KbBatch, type KbDecision, type KbDetail, type KbDrop } from './api';
import en from './messages.en';
import './kb.css';

type KbT = T<typeof en>;
type Problem = 'gone' | 'owner_only' | 'unreachable' | 'failed';

/** null: a 401, which the shell's sign-in redirect already handles (WEB-UI FR-UI-5). */
const problemOf = (e: unknown): Problem | null => {
  if (!(e instanceof ApiError)) return 'unreachable';
  if (e.status === 401) return null;
  if (e.status === 404 || e.status === 409) return 'gone';
  if (e.status === 403) return 'owner_only';
  if (e.status === 0 || e.status >= 500) return 'unreachable';
  return 'failed';
};

const titleOf = (b: KbBatch, t: KbT) => b.lesson_title ?? t('own');

function Text({ value }: { value: string }) {
  return <span lang={textLang(value)}>{value}</span>;
}

/** A book or model string inside a sentence, isolated so a bidi control in it cannot reorder the rest. */
const iso = (value: string) => <bdi lang={textLang(value)}>{value}</bdi>;

const requires = (concept: string, required: string, t: KbT) =>
  interleave(t('requires'), { concept: iso(concept), required: iso(required) });

function dropText(d: KbDrop, t: KbT) {
  const item = typeof d.item === 'string' ? iso(d.item) : requires(d.item[0], d.item[1], t);
  return interleave(t('drop'), { kind: t.enum('kind', d.kind), item, reason: t.enum('reason', d.reason) });
}

function Details({ detail, t }: { detail: KbDetail; t: KbT }) {
  return (
    <>
      {detail.concepts.length > 0 ? (
        <>
          <h3>{t('section.concepts')}</h3>
          <ul role="list" className="kb-items">
            {detail.concepts.map((c) => (
              <li key={c.id}>
                <code>{c.id}</code> <Text value={c.label} />
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {detail.aliases.length > 0 ? (
        <>
          <h3>{t('section.aliases')}</h3>
          <ul role="list" className="kb-items">
            {detail.aliases.map((a) => (
              <li key={a.alias}>{interleave(t('alias'), { alias: iso(a.alias), concept: iso(a.concept_id) })}</li>
            ))}
          </ul>
        </>
      ) : null}
      {detail.edges.length > 0 ? (
        <>
          <h3>{t('section.edges')}</h3>
          <ul role="list" className="kb-items">
            {detail.edges.map((e) => (
              <li key={`${e.concept_id} ${e.requires_id}`}>
                <span>{requires(e.concept_id, e.requires_id, t)}</span>
                {e.source !== null ? (
                  <span className="kb-source muted">
                    <span>{t('source')}</span> <Text value={e.source} />
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {detail.dropped.length > 0 ? (
        <>
          <h3>{t('section.dropped')}</h3>
          <ul role="list" className="kb-items">
            {detail.dropped.map((d, i) => (
              <li key={i}>{dropText(d, t)}</li>
            ))}
          </ul>
        </>
      ) : null}
    </>
  );
}

type RowProps = {
  batch: KbBatch;
  open: boolean;
  onToggle: () => void;
  onDone: (batch: KbBatch, approve: boolean, decision: KbDecision) => Promise<void>;
  onGone: () => Promise<void>;
  api: KbApi;
  t: KbT;
  locale: string;
};

function Row({ batch, open, onToggle, onDone, onGone, api, t, locale }: RowProps) {
  const [detail, setDetail] = useState<KbDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);
  const title = titleOf(batch, t);

  // One GET per expansion; collapsing forgets the details.
  useEffect(() => {
    setDetail(null);
    setProblem(null);
    if (!open) return;
    let live = true;
    api.detail(batch.id).then(
      (d) => live && setDetail(d),
      (e: unknown) => live && setProblem(problemOf(e)),
    );
    return () => {
      live = false;
    };
  }, [open, api, batch.id]);

  const decide = async (approve: boolean) => {
    setBusy(true);
    setProblem(null);
    let decision: KbDecision;
    try {
      decision = await api.decide(batch.id, approve);
    } catch (e) {
      setBusy(false);
      const p = problemOf(e);
      if (p === 'gone') await onGone();
      else setProblem(p);
      return;
    }
    setBusy(false);
    await onDone(batch, approve, decision);
  };

  const counts = t('counts', {
    concepts: t('count.concepts', { count: batch.concepts }),
    aliases: t('count.aliases', { count: batch.aliases }),
    edges: t('count.edges', { count: batch.edges }),
  });

  return (
    <li className="signup-row" data-row={batch.id}>
      <div className="kb-who">
        <span className="kb-title" lang={textLang(title)}>
          {title}
        </span>
        <span className="kb-meta muted">
          <time dateTime={batch.created_at}>{relativeTime(batch.created_at, Date.now(), locale)}</time>
        </span>
        <span className="kb-meta muted">{counts}</span>
      </div>
      <div className="state-actions">
        <Button
          data-review=""
          variant="outline"
          color="neutral"
          size="sm"
          aria-expanded={open}
          aria-label={t('review.label', { title })}
          onClick={onToggle}
        >
          {t('review')}
        </Button>
      </div>
      {open && detail ? (
        <div className="kb-detail">
          <Details detail={detail} t={t} />
          <div className="state-actions">
            <Button size="sm" aria-label={t('approve.label', { title })} disabled={busy} onClick={() => void decide(true)}>
              {t('approve')}
            </Button>
            <Button
              variant="outline"
              color="danger"
              size="sm"
              aria-label={t('reject.label', { title })}
              disabled={busy}
              onClick={() => void decide(false)}
            >
              {t('reject')}
            </Button>
          </div>
        </div>
      ) : null}
      {problem ? (
        <div className="kb-problem error">
          <p>{t(`problem.${problem}`)}</p>
        </div>
      ) : null}
    </li>
  );
}

function Loading({ t }: { t: KbT }) {
  return (
    <div>
      {/* WEB-UI FR-UI-11: a status with hidden text, no aria-busy. */}
      <p role="status" className="visually-hidden">
        {t('loading')}
      </p>
      <div aria-hidden="true">
        <Skeleton.Root>
          <Skeleton.Item variant="text" width="60%" />
          <Skeleton.Item variant="text" width="80%" />
        </Skeleton.Root>
      </div>
    </div>
  );
}

export function ConceptsPage() {
  const { http } = useServices();
  const api = useMemo(
    () => createKbApi(http ?? { fetch: (...a: Parameters<typeof fetch>) => globalThis.fetch(...a), onUnauthorized: () => undefined }),
    [http],
  );
  const t = useT('kb', en);
  const { formatLocale } = useLocale();
  const client = useQueryClient();
  const q = useQuery({ queryKey: KB_KEY, queryFn: api.list, staleTime: Infinity });
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  const [announcement, setAnnouncement] = useState('');
  const headingRef = useRef<HTMLHeadingElement>(null);
  const listRef = useRef<HTMLUListElement>(null);

  const toggle = (id: string) =>
    setOpen((now) => {
      const next = new Set(now);
      if (!next.delete(id)) next.add(id);
      return next;
    });

  // Any decision may change another batch's review: close every open detail, then refetch the list.
  const refresh = async (message: string) => {
    setOpen(new Set());
    setAnnouncement(message);
    await client.invalidateQueries({ queryKey: KB_KEY });
  };

  // After a decision or a 404/409: focus the next row's Review button, or the heading when the list is empty.
  const settle = async (batch: KbBatch, message: string) => {
    const reviews = () => [...(listRef.current?.querySelectorAll<HTMLElement>('[data-review]') ?? [])];
    const index = reviews().findIndex((el) => el.closest('[data-row]')?.getAttribute('data-row') === batch.id);
    await refresh(message);
    window.setTimeout(() => {
      const now = reviews();
      const next = now[Math.min(Math.max(0, index), now.length - 1)];
      if (next) next.focus();
      else headingRef.current?.focus();
    }, 0);
  };

  const onDone = (batch: KbBatch, approve: boolean, d: KbDecision) =>
    settle(
      batch,
      approve
        ? [t('done.approve', { version: d.version }), ...(d.dropped.length > 0 ? [t('done.dropped', { count: d.dropped.length })] : [])].join(' ')
        : t('done.reject'),
    );

  return (
    <section className="page kb" aria-labelledby="kb-title">
      <h1 id="kb-title" ref={headingRef} tabIndex={-1}>
        {t('title')}
      </h1>
      <p className="lead">{t('lead')}</p>
      {q.isPending ? (
        <Loading t={t} />
      ) : q.isError ? (
        <div className="error state-actions">
          <p>{t('load_failed')}</p>
          <Button variant="outline" color="neutral" onClick={() => void q.refetch()}>
            {t('retry')}
          </Button>
        </div>
      ) : (
        <>
          <p className="muted">{t('version', { version: q.data.version })}</p>
          <p role="status" className="kb-announce">
            {announcement}
          </p>
          {q.data.batches.length === 0 ? (
            <p className="muted">{t('none')}</p>
          ) : (
            <ul ref={listRef} role="list" aria-labelledby="kb-title" className="signup-list">
              {q.data.batches.map((b) => (
                <Row
                  key={b.id}
                  batch={b}
                  open={open.has(b.id)}
                  onToggle={() => toggle(b.id)}
                  onDone={onDone}
                  onGone={() => settle(b, t('problem.gone'))}
                  api={api}
                  t={t}
                  locale={formatLocale}
                />
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}

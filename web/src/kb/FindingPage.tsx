// WEB-KB FR-KBUI-7: a finding's page (`/knowledge/findings/$findingId`): its words, its citations and, for the owner, the
// passage of each live citation (POST /api/open with {id} only, once per click). A passage is shown only when the open
// response's first card holds the same id, layer L1 and a cite entry with the citation's span and quote hash.
import { Button } from '@acme/ui/button';
import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useState } from 'react';
import { ApiError } from '../app/api';
import { textLang, useT } from '../ui/i18n';
import { KNOWLEDGE_KEY, type KbFinding, type KbOpen, type KnowledgeApi } from './knowledge-api';
import { KnowledgeNav, Lang, Loading, generic, useKnowledgeApi, useRole, WhenTime, type KnowledgeT } from './knowledge-parts';
import en from './messages.en';

const CANONICAL_UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
type Citation = KbFinding['citations'][number];
type Passage = { status: 'busy' } | { status: 'ok'; text: string; more: boolean } | { status: 'failed' };

/** The passage of a citation, from the open response's first card, under FR-KBUI-7's checks; null when they fail. */
const passageOf = (body: KbOpen, c: Citation) => {
  const card = body.cards[0];
  if (!card || card.id !== c.spn || card.layer !== 'L1' || card.text.length === 0) return null;
  if (!card.cite.some((e) => e.spn === c.spn && e.quote_sha256 === c.quote_sha256)) return null;
  return { text: card.text, more: card.more === true };
};

export function FindingPage({ findingId }: { findingId: string }) {
  const t = useT('kb', en);
  const api = useKnowledgeApi();
  const role = useRole();
  const valid = CANONICAL_UUID.test(findingId);
  const q = useQuery({
    queryKey: [...KNOWLEDGE_KEY, 'finding', findingId],
    queryFn: () => api.finding(findingId),
    enabled: valid,
  });
  if (!valid) {
    return (
      <section className="kb knowledge">
        <h1>{t('finding.notfound')}</h1>
        <KnowledgeNav />
      </section>
    );
  }
  return (
    <section className="kb knowledge">
      {q.isPending ? <Loading label={t('finding.loading')} /> : null}
      {q.isError ? (
        q.error instanceof ApiError && q.error.code === 'finding_not_found' ? (
          <h1>{t('finding.notfound')}</h1>
        ) : (
          <div>
            {q.error instanceof ApiError && generic(t, q.error.status) ? <p>{generic(t, q.error.status)}</p> : null}
            <button type="button" className="btn" onClick={() => void q.refetch()}>
              {t('retry')}
            </button>
          </div>
        )
      ) : null}
      {q.data ? (
        <>
          <h1>{t.enum('kind', q.data.kind)}</h1>
          <Lang as="p" text={q.data.body} className="kb-body" />
          <dl className="kb-facts">
            <div>
              <dt>{t('label.state')}</dt>
              <dd>{t.enum('state', q.data.state)}</dd>
            </div>
            <div>
              <dt>{t('label.author')}</dt>
              <dd>{t.enum('author', q.data.author)}</dd>
            </div>
            {q.data.verified ? (
              <div>
                <dt>{t('label.verification')}</dt>
                <dd>{t('finding.verified')}</dd>
              </div>
            ) : null}
            {q.data.credibility !== null ? (
              <div>
                <dt>{t('label.credibility')}</dt>
                <dd>{t('finding.credibility', { n: q.data.credibility })}</dd>
              </div>
            ) : null}
            <div>
              <dt>{t('label.sectors')}</dt>
              <dd>
                {q.data.sectors.map((s) => (
                  <Link key={s} to={`/knowledge/sectors/${s}`}>
                    <code>{s}</code>
                  </Link>
                ))}
              </dd>
            </div>
            <div>
              <dt>{t('label.concepts')}</dt>
              <dd>
                {q.data.concepts.map((c) => (
                  <code key={c}>{c}</code>
                ))}
              </dd>
            </div>
            <div>
              <dt>{t('label.created')}</dt>
              <dd>
                <WhenTime iso={q.data.created_at} locale={t.locale} />
              </dd>
            </div>
            {q.data.decided_at !== null ? (
              <div>
                <dt>{t('label.decided')}</dt>
                <dd>
                  <WhenTime iso={q.data.decided_at} locale={t.locale} />
                </dd>
              </div>
            ) : null}
            {q.data.superseded_by.length > 0 ? (
              <div>
                <dt>{t('label.superseded')}</dt>
                <dd>
                  {q.data.superseded_by.map((id) => (
                    <FindingLink key={id} id={id} t={t} />
                  ))}
                </dd>
              </div>
            ) : null}
          </dl>
          {/* Keyed by the finding: a passage opened on one finding never shows under another (FR-KBUI-7). */}
          <Citations key={q.data.id} finding={q.data} api={api} owner={role === 'owner'} t={t} />
          <Links finding={q.data} t={t} />
          <KnowledgeNav />
        </>
      ) : null}
    </section>
  );
}

function FindingLink({ id, t }: { id: string; t: KnowledgeT }) {
  return <Link to={`/knowledge/findings/${id}`}>{t('finding.link', { id: id.slice(0, 8) })}</Link>;
}

function Citations({ finding, api, owner, t }: { finding: KbFinding; api: KnowledgeApi; owner: boolean; t: KnowledgeT }) {
  const [passages, setPassages] = useState<Record<number, Passage>>({});
  const open = async (index: number, c: Citation) => {
    setPassages((now) => ({ ...now, [index]: { status: 'busy' } }));
    try {
      const body = await api.open(c.spn);
      const passage = passageOf(body, c);
      setPassages((now) => ({ ...now, [index]: passage ? { status: 'ok', ...passage } : { status: 'failed' } }));
    } catch {
      setPassages((now) => ({ ...now, [index]: { status: 'failed' } }));
    }
  };
  return (
    <>
      <h2>{t('finding.citations')}</h2>
      <ul role="list" aria-label={t('finding.citations')} className="kb-list">
        {finding.citations.map((c, i) => {
          const n = i + 1;
          const passage = passages[i];
          return (
            <li key={c.spn} className="kb-row">
              <code className="kb-id">{c.spn}</code> <span>{c.live ? t('finding.live') : t('finding.notlive')}</span>
              {owner && c.live ? (
                <Button
                  variant="outline"
                  color="neutral"
                  size="sm"
                  disabled={passage?.status === 'busy'}
                  onClick={() => void open(i, c)}
                >
                  {t('finding.open', { n })}
                </Button>
              ) : null}
              {passage?.status === 'ok' ? (
                <>
                  <blockquote lang={textLang(passage.text)}>{passage.text}</blockquote>
                  {passage.more ? <p>{t('finding.passage.shortened')}</p> : null}
                </>
              ) : null}
              {passage?.status === 'failed' ? <p>{t('finding.passage.failed')}</p> : null}
            </li>
          );
        })}
      </ul>
    </>
  );
}

/** The links by direction (FR-KBUI-7): an `in` supersedes link is omitted, since its other end is the same finding. */
function Links({ finding, t }: { finding: KbFinding; t: KnowledgeT }) {
  const groups = new Map<string, KbFinding['links']>();
  for (const link of finding.links) {
    if (link.type === 'supersedes' && link.direction === 'in') continue;
    const key = `${link.direction}.${link.type}`;
    groups.set(key, [...(groups.get(key) ?? []), link]);
  }
  return (
    <section aria-label={t('finding.links')}>
      <h2>{t('finding.links')}</h2>
      {[...groups].map(([key, links]) => (
        <div key={key}>
          <h3>{t(`link.${key}` as 'link.out.supports')}</h3>
          <ul role="list" className="kb-list">
            {links.map((link) => (
              <li key={link.id}>
                <FindingLink id={link.other.finding} t={t} />
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

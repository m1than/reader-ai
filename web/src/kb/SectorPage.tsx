// WEB-KB FR-KBUI-6: a sector's page (`/knowledge/sectors/$`). The raw splat is checked before any request against SRV-KB
// FR-KB-13's pattern and 96 characters; the id is never parsed, so `2024` and `true` are sent as those characters.
import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { KNOWLEDGE_KEY, type KbFindingRow, type KbSector } from './knowledge-api';
import {
  FindingFacts,
  KnowledgeNav,
  Lang,
  Loading,
  generic,
  kindWord,
  sentence,
  useKnowledgeApi,
  type KnowledgeT,
} from './knowledge-parts';
import { textLang, useT } from '../ui/i18n';
import { ApiError } from '../app/api';
import en from './messages.en';

// SRV-KB FR-KB-13's sector pattern (server/src/reader/kb/model.py SECTOR_ID): up to three slash-separated levels.
const SECTOR_ID = /^[a-z0-9]+(?:-[a-z0-9]+)*(?:\/[a-z0-9]+(?:-[a-z0-9]+)*){0,2}$/;
export const validSectorId = (id: string): boolean => id.length <= 96 && SECTOR_ID.test(id);

/** The ancestors of a sector id, top first: `a/b/c` has `a` and `a/b` (SRV-KB's lineage(id)[:-1]). */
export const ancestorsOf = (id: string): string[] => {
  const parts = id.split('/');
  return parts.slice(0, -1).map((_, i) => parts.slice(0, i + 1).join('/'));
};

export function FindingRows({ findings, t }: { findings: KbFindingRow[]; t: KnowledgeT }) {
  return (
    <ul role="list" aria-label={t('sector.findings')} className="kb-list">
      {findings.map((f) => (
        <li key={f.id} className="kb-row">
          <FindingFacts finding={f} t={t} />
          <div className="state-actions">
            <Link to={`/knowledge/findings/${f.id}`}>{t('sector.open', { kind: kindWord(t, f.kind) })}</Link>
          </div>
        </li>
      ))}
    </ul>
  );
}

export function SectorPage({ id }: { id: string }) {
  const t = useT('kb', en);
  const api = useKnowledgeApi();
  const valid = validSectorId(id);
  const q = useQuery({
    queryKey: [...KNOWLEDGE_KEY, 'sector', id],
    queryFn: () => api.sector(id),
    enabled: valid,
  });
  if (!valid) {
    return (
      <section className="kb knowledge">
        <h1>{t('sector.notfound')}</h1>
        <KnowledgeNav />
      </section>
    );
  }
  return (
    <section className="kb knowledge">
      {q.isPending ? <Loading label={t('sector.loading')} /> : null}
      {q.isError ? <SectorError error={q.error} t={t} onRetry={() => void q.refetch()} /> : null}
      {q.data ? <SectorBody sector={q.data} t={t} /> : null}
      <KnowledgeNav />
    </section>
  );
}

function SectorError({ error, t, onRetry }: { error: unknown; t: KnowledgeT; onRetry: () => void }) {
  if (error instanceof ApiError && error.code === 'sector_not_found') return <h1>{t('sector.notfound')}</h1>;
  const text = error instanceof ApiError ? generic(t, error.status) : t('problem.unreachable');
  return (
    <div>
      {text ? <p>{text}</p> : null}
      <button type="button" className="btn" onClick={onRetry}>
        {t('retry')}
      </button>
    </div>
  );
}

function SectorBody({ sector, t }: { sector: KbSector; t: KnowledgeT }) {
  const ancestors = ancestorsOf(sector.id);
  return (
    <>
      <nav aria-label={t('sector.breadcrumb')} className="kb-breadcrumb">
        <ol>
          <li>
            <Link to="/knowledge">{t('sector.map')}</Link>
          </li>
          {ancestors.map((a) => (
            <li key={a}>
              <Link to={`/knowledge/sectors/${a}`}>
                <code>{a}</code>
              </Link>
            </li>
          ))}
          <li>
            <span aria-current="page" lang={textLang(sector.title)}>
              {sector.title}
            </span>
          </li>
        </ol>
      </nav>
      <h1>
        <Lang text={sector.title} />
      </h1>
      <p>
        <span>{t.enum('origin', sector.origin)}</span> · <code className="kb-id">{sector.id}</code>
      </p>
      {sector.children.length > 0 ? (
        <>
          <h2>{t('sector.children')}</h2>
          <ul role="list" aria-label={t('sector.children')} className="kb-list">
            {sector.children.map((c) => (
              <li key={c.id} className="kb-row">
                <Link to={`/knowledge/sectors/${c.id}`}>{sentence(t, 'map.open', c.title)}</Link>{' '}
                <code className="kb-id">{c.id}</code>
                <div className="kb-meta muted">
                  <span>{t('subsections', { count: c.children })}</span> · <span>{t('findings.count', { count: c.findings })}</span>
                </div>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {sector.related.length > 0 ? (
        <>
          <h2>{t('sector.related')}</h2>
          <ul role="list" aria-label={t('sector.related')} className="kb-list">
            {sector.related.map((r) => (
              <li key={r}>
                <Link to={`/knowledge/sectors/${r}`}>
                  <code>{r}</code>
                </Link>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      <h2>{t('sector.findings')}</h2>
      {sector.findings.length === 0 ? <p>{t('sector.empty')}</p> : <FindingRows findings={sector.findings} t={t} />}
      {sector.findings_total > sector.findings.length ? (
        <p>{t('sector.showing', { shown: sector.findings.length, total: sector.findings_total, count: sector.findings_total })}</p>
      ) : null}
    </>
  );
}

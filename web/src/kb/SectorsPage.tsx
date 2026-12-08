// WEB-KB FR-KBUI-5: the sector map (`/knowledge`). The top level comes from GET /api/kb/sectors; a row with children opens
// on its toggle, one GET per row (collapse and re-expansion send nothing). Every title is text with its language.
import { Button } from '@acme/ui/button';
import { useQuery, type UseQueryResult } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useState } from 'react';
import { KNOWLEDGE_KEY, type KbSectorRow, type KnowledgeApi } from './knowledge-api';
import { KnowledgeNav, Lang, Loading, sentence, useKnowledgeApi, type KnowledgeT } from './knowledge-parts';
import { useT } from '../ui/i18n';
import en from './messages.en';
import './kb.css';

const sectorHref = (id: string) => `/knowledge/sectors/${id}`;

/** One sector and, when it has children, its toggle; the children are one query, kept once loaded. */
function SectorItem({ row, api, t }: { row: KbSectorRow; api: KnowledgeApi; t: KnowledgeT }) {
  const [open, setOpen] = useState(false);
  const children = useQuery({
    queryKey: [...KNOWLEDGE_KEY, 'sectors', row.id],
    queryFn: () => api.sectors(row.id),
    enabled: open,
    staleTime: Infinity,
    select: (body) => body.sectors,
  });
  return (
    <li className="kb-row">
      <div className="kb-row-head">
        <Link to={sectorHref(row.id)} className="kb-title">
          {sentence(t, 'map.open', row.title)}
        </Link>{' '}
        <code className="kb-id">{row.id}</code>
      </div>
      <div className="kb-meta muted">
        <span>{t('subsections', { count: row.children })}</span> · <span>{t('findings.count', { count: row.findings })}</span>
      </div>
      <div className="state-actions">
        {row.children > 0 ? (
          <Button
            variant="outline"
            color="neutral"
            size="sm"
            aria-expanded={open}
            aria-label={t('map.show.label', { title: row.title })}
            onClick={() => setOpen((now) => !now)}
          >
            {t('map.show')}
          </Button>
        ) : null}
      </div>
      {open ? (
        <SectorChildren label={t('sector.children')} state={children} api={api} t={t} />
      ) : null}
    </li>
  );
}

function SectorChildren({
  label,
  state,
  api,
  t,
}: {
  label: string;
  state: UseQueryResult<KbSectorRow[], Error>;
  api: KnowledgeApi;
  t: KnowledgeT;
}) {
  if (state.isError) {
    return (
      <div>
        <p>{t('map.error')}</p>
        <Button variant="outline" color="neutral" size="sm" onClick={() => void state.refetch()}>
          {t('retry')}
        </Button>
      </div>
    );
  }
  if (state.isPending || !state.data) return <Loading label={t('map.loading')} />;
  return <SectorList label={label} rows={state.data} api={api} t={t} />;
}

export function SectorList({ label, rows, api, t }: { label: string; rows: KbSectorRow[]; api: KnowledgeApi; t: KnowledgeT }) {
  return (
    <ul role="list" aria-label={label} className="kb-list">
      {rows.map((row) => (
        <SectorItem key={row.id} row={row} api={api} t={t} />
      ))}
    </ul>
  );
}

export function SectorsPage() {
  const t = useT('kb', en);
  const api = useKnowledgeApi();
  const top = useQuery({ queryKey: [...KNOWLEDGE_KEY, 'sectors', null], queryFn: () => api.sectors() });
  return (
    <section className="kb knowledge">
      <h1>{t('map.title')}</h1>
      <p>{t('map.lead')}</p>
      <KnowledgeNav current="map" />
      {top.isPending ? <Loading label={t('map.loading')} /> : null}
      {top.isError ? (
        <div>
          <p>{t('map.error')}</p>
          <Button variant="outline" color="neutral" onClick={() => void top.refetch()}>
            {t('retry')}
          </Button>
        </div>
      ) : null}
      {top.data ? (
        top.data.sectors.length === 0 ? (
          <p>{t('map.empty')}</p>
        ) : (
          <SectorList label={t('map.list')} rows={top.data.sectors} api={api} t={t} />
        )
      ) : null}
    </section>
  );
}

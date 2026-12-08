// WEB-KB FR-KBUI-9: the book turned around (owner only; the route layer checks the role, WEB-UI FR-UI-37). The picker
// lists the imported books (GET /api/materials); a book's page shows its sections in reading order with their marks,
// page ranges, findings, sectors and what they still need (GET /api/kb/turned). The page computes no mark or order.
import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { ApiError } from '../app/api';
import { textLang, useT } from '../ui/i18n';
import { KNOWLEDGE_KEY, type KbTurned } from './knowledge-api';
import { KnowledgeNav, Lang, Loading, generic, useKnowledgeApi, type KnowledgeT } from './knowledge-parts';
import en from './messages.en';

const SHA256 = /^[0-9a-f]{64}$/;
const MAX_INDENT = 5;

export function BookPickerPage() {
  const t = useT('kb', en);
  const api = useKnowledgeApi();
  const q = useQuery({ queryKey: [...KNOWLEDGE_KEY, 'materials'], queryFn: () => api.materials() });
  const imported = (q.data?.materials ?? []).filter((m) => m.status === 'imported');
  return (
    <section className="kb knowledge">
      <h1>{t('picker.title')}</h1>
      <KnowledgeNav current="book" />
      {q.isPending ? <Loading label={t('picker.loading')} /> : null}
      {q.isError ? (
        <div>
          {q.error instanceof ApiError && generic(t, q.error.status) ? <p>{generic(t, q.error.status)}</p> : null}
          <button type="button" className="btn" onClick={() => void q.refetch()}>
            {t('retry')}
          </button>
        </div>
      ) : null}
      {q.data ? (
        imported.length === 0 ? (
          <p>{t('picker.empty')}</p>
        ) : (
          <ul role="list" aria-label={t('picker.list')} className="kb-list">
            {imported.map((m) => (
              <li key={m.sha256} className="kb-row">
                <Link to={`/knowledge/book/${m.sha256}`}>
                  <Lang text={m.title} />
                </Link>{' '}
                <span className="kb-meta muted">
                  {m.page_count === null ? t('picker.unknown') : t('picker.pages', { count: m.page_count })}
                </span>
              </li>
            ))}
          </ul>
        )
      ) : null}
    </section>
  );
}

export function BookPage({ material }: { material: string }) {
  const t = useT('kb', en);
  const api = useKnowledgeApi();
  const valid = SHA256.test(material);
  const q = useQuery({
    queryKey: [...KNOWLEDGE_KEY, 'turned', material],
    queryFn: () => api.turned(material),
    enabled: valid,
  });
  if (!valid) {
    return (
      <section className="kb knowledge">
        <h1>{t('book.notfound')}</h1>
        <KnowledgeNav current="book" />
      </section>
    );
  }
  return (
    <section className="kb knowledge">
      {q.isPending ? <Loading label={t('book.loading')} /> : null}
      {q.isError ? <BookError error={q.error} t={t} onRetry={() => void q.refetch()} /> : null}
      {q.data ? <Turned body={q.data} t={t} /> : null}
      <KnowledgeNav current="book" />
    </section>
  );
}

function BookError({ error, t, onRetry }: { error: unknown; t: KnowledgeT; onRetry: () => void }) {
  if (error instanceof ApiError && error.status === 404) return <h1>{t('book.nopack')}</h1>;
  const text = error instanceof ApiError ? generic(t, error.status) : t('problem.unreachable');
  return (
    <div>
      <p>{t('book.error')}</p>
      {text ? <p>{text}</p> : null}
      <button type="button" className="btn" onClick={onRetry}>
        {t('retry')}
      </button>
    </div>
  );
}

const pagesOf = (pages: number[] | null, t: KnowledgeT): string => {
  if (pages === null || pages.length === 0) return t('book.nopage');
  const [first, last] = [pages[0]!, pages[pages.length - 1]!];
  return first === last ? t('book.page', { first }) : t('book.pages', { first, last });
};

function Turned({ body, t }: { body: KbTurned; t: KnowledgeT }) {
  return (
    <>
      <h1>{t('book.title')}</h1>
      <p>{t('book.lead')}</p>
      <p>{t('version', { version: body.registry_version })}</p>
      {body.sections.length === 0 ? (
        <p>{t('book.empty')}</p>
      ) : (
        <ul role="list" aria-label={t('book.list')} className="kb-list">
          {body.sections.map((s) => (
            <li key={s.seq} data-indent={Math.min(s.level - 1, MAX_INDENT)} className="kb-row">
              <span data-section-title="" lang={textLang(s.title)} className="kb-title">
                {s.title}
              </span>
              <div className="kb-meta">
                <span>{pagesOf(s.pages, t)}</span> · <span>{t('findings.count', { count: s.findings })}</span> ·{' '}
                <span>{t.enum('mark', s.mark)}</span>
              </div>
              {s.sectors.length > 0 ? (
                <p>
                  {s.sectors.map((sector) => (
                    <Link key={sector} to={`/knowledge/sectors/${sector}`}>
                      <code>{sector}</code>
                    </Link>
                  ))}
                </p>
              ) : null}
              {/* Each missing concept is one presentational item: the sections are the list's only listitems. */}
              {s.missing.length > 0 ? (
                <ul role="none" className="kb-list">
                  {s.missing.map((m) => (
                    <li key={m.concept} role="none">
                      {m.sectors.length > 0 ? (
                        <>
                          <p>{t('book.needs', { concept: m.concept })}</p>
                          <p>
                            {m.sectors.map((sector) => (
                              <Link key={sector} to={`/knowledge/sectors/${sector}`}>
                                <code>{sector}</code>
                              </Link>
                            ))}
                          </p>
                        </>
                      ) : (
                        <p>{t('book.needs.unknown', { concept: m.concept })}</p>
                      )}
                    </li>
                  ))}
                </ul>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

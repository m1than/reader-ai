// WEB-KB's shared parts of the knowledge pages (FR-KBUI-5..14): the API client for the page, the role from the shell's
// /api/me, the local nav, the loading state, text with its language, the finding row and the decision buttons' texts.
// Book, model and learner text reaches the DOM as text only (INV-KBUI-4): no HTML string, no storage, no console call.
import { Skeleton } from '@acme/ui/skeleton';
import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useMemo, type ReactNode } from 'react';
import { createApi } from '../app/api';
import { useServices } from '../app/context';
import { queries } from '../app/queries';
import { relativeTime } from '../accounts/SignupsPage';
import { interleave, textLang, useLocale, useT, type T } from '../ui/i18n';
import { createKnowledgeApi, type KbFindingRow } from './knowledge-api';
import en from './messages.en';
// Loaded with every knowledge page (not only the map): FR-KBUI-6, -7, -8, -9 need the wrapping rules too.
import './kb.css';

export type KnowledgeT = T<typeof en>;

/** The page's API client, built from the shell's fetch and 401 hook (Services.http), as the concept page builds its own. */
export const useKnowledgeApi = () => {
  const { http } = useServices();
  return useMemo(
    () => createKnowledgeApi(http ?? { fetch: (...a: Parameters<typeof fetch>) => globalThis.fetch(...a), onUnauthorized: () => undefined }),
    [http],
  );
};

/** The signed-in role from the shell's /api/me query (the same cache entry as the shell's). */
export const useRole = (): 'owner' | 'learner' | undefined => {
  const { http } = useServices();
  const api = useMemo(
    () => createApi(http ?? { fetch: (...a: Parameters<typeof fetch>) => globalThis.fetch(...a), onUnauthorized: () => undefined }),
    [http],
  );
  const me = useQuery(queries(api).me());
  return me.data?.role === 'owner' ? 'owner' : me.data?.role === 'learner' ? 'learner' : undefined;
};

export type NavKey = 'map' | 'review' | 'book' | 'concepts';

/** The local nav of the knowledge pages (FR-KBUI-11): Book and Concepts to review for the owner only. */
export function KnowledgeNav({ current }: { current?: NavKey }) {
  const t = useT('kb', en);
  const role = useRole();
  const items: { key: NavKey; to: string; label: string }[] = [
    { key: 'map', to: '/knowledge', label: t('nav.map') },
    { key: 'review', to: '/knowledge/review', label: t('nav.review') },
    ...(role === 'owner'
      ? [
          { key: 'book' as const, to: '/knowledge/book', label: t('nav.book') },
          { key: 'concepts' as const, to: '/concepts', label: t('nav.concepts') },
        ]
      : []),
  ];
  return (
    <nav aria-label={t('nav.label')} className="kb-nav">
      <ul role="list" className="kb-nav-list">
        {items.map((item) => (
          <li key={item.key}>
            <Link to={item.to} aria-current={current !== undefined && item.key === current ? 'page' : undefined}>
              {item.label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/** WEB-UI FR-UI-11's loading pattern: a status with hidden text, and a skeleton. */
export function Loading({ label }: { label: string }) {
  return (
    <div>
      <p role="status" className="visually-hidden">
        {label}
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

/** Text from the book, the model or the learner, with its own language (FR-KBUI-14's `lang`). */
export function Lang({ text, as: Tag = 'span', className }: { text: string; as?: 'span' | 'p' | 'h1' | 'h2' | 'div'; className?: string }) {
  return (
    <Tag lang={textLang(text)} className={className}>
      {text}
    </Tag>
  );
}

/** A catalogue sentence with a title inside it: the title is wrapped in `bdi` (FR-KBUI-14), in its own language. */
export const sentence = (t: KnowledgeT, key: keyof typeof en & string, title: string): ReactNode[] =>
  interleave(t(key, { title: '{title}' }), { title: <bdi lang={textLang(title)}>{title}</bdi> });

/** A kind's word, lower case, for an accessible name ("Accept conclusion 1"). */
export const kindWord = (t: KnowledgeT, kind: string): string => t.enum('kind', kind).toLocaleLowerCase(t.locale);

/** The time as relative text in a `time` element with its exact value (FR-KBUI-6). */
export function WhenTime({ iso, locale }: { iso: string; locale: string }) {
  return <time dateTime={iso}>{relativeTime(iso, Date.now(), locale)}</time>;
}

/** A finding row's five parts (FR-KBUI-6): the kind, the body, the state, the created time and the link to the page. */
export function FindingFacts({ finding, t }: { finding: KbFindingRow; t: KnowledgeT }) {
  const { formatLocale } = useLocale();
  return (
    <>
      <span className="kb-kind">{t.enum('kind', finding.kind)}</span>
      <Lang as="p" text={finding.body} className="kb-body" />
      <span className="kb-state">{t.enum('state', finding.state)}</span>
      <WhenTime iso={finding.created_at} locale={formatLocale} />
    </>
  );
}

/** The problem text of a failed request in a region (FR-KBUI-12); a 401 is the shell's sign-in redirect (FR-UI-5). */
export const generic = (t: KnowledgeT, status: number): string | null => {
  if (status === 401) return null;
  if (status === 0 || status >= 500) return t('problem.unreachable');
  return t('problem.failed');
};

/** A list of one region, labelled for the accessible name; the rows are the caller's. */
export function Region({ label, children, id }: { label: string; children: ReactNode; id?: string }) {
  return (
    <section aria-label={label} id={id} className="kb-region">
      <h2>{label}</h2>
      {children}
    </section>
  );
}

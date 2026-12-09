// Route table (WEB-UI FR-UI-3, FR-UI-12): `/` the lesson list, `/lessons/$lessonId` the lesson view (lazy),
// `/import` the import page for the owner (lazy), `/materials/$materialId/freshness` the freshness card (lazy;
// WEB-FRESH FR-FRESHUI-8's id rule), anything else not-found. A lesson id outside the pattern renders not-found without a request. The root
// route renders the shell (FR-UI-11): skip link, header, course sidebar and the single `main#content`, so header and
// sidebar links are router links.
import { Button } from '@acme/ui/button';
import { Skeleton } from '@acme/ui/skeleton';
import { useQuery } from '@tanstack/react-query';
import { createRootRoute, createRoute, createRouter, Outlet, useParams, useRouterState, type RouterHistory } from '@tanstack/react-router';
import { lazy, Suspense, useContext, useEffect, useState, type ReactNode } from 'react';
import { useLocale, useT, withAreas } from '../ui/i18n';
import { WarningIcon } from '../ui/icons';
import en from './messages.en';
import { StateBlock } from '../ui/StateBlock';
import { NotFound } from './NotFound';
import { isMaterialId } from '../fresh/entry';
import type { LessonSummary } from './api';
import { useServices } from './context';
import { CourseSidebar } from './CourseSidebar';
import { Header } from './Header';
import { LessonList } from './LessonList';
import { queries } from './queries';
import { navigated } from '../session/first-action';
import { ShellContext } from './shell';

const LESSON_ID = /^[A-Za-z0-9_-][A-Za-z0-9._-]{0,127}$/;

export const isLessonId = (id: string): boolean => LESSON_ID.test(id) && id !== '.' && id !== '..';

// FR-UI-31: each lazy route loads its areas' Russian catalogues together with its chunk (withAreas).
const LessonPage = lazy(
  withAreas(() => import('../notebook/LessonPage').then((m) => ({ default: m.LessonPage })), ['notebook', 'render', 'tutor', 'manage']),
);
// FR-UI-13 mount note: WEB-IMPORT's page composes WEB-PLAN's page with the upload sections.
const ImportPage = lazy(withAreas(() => import('../import/ImportPage').then((m) => ({ default: m.ImportPage })), ['import', 'import/plan', 'manage', 'goal']));
// FR-UI-35: SRV-GOAL's goal page, a lazy chunk with its own catalogues, for every signed-in user.
const GoalPage = lazy(withAreas(() => import('../goal/GoalPage').then((m) => ({ default: m.GoalPage })), ['goal']));
// FR-UI-14: WEB-ACCOUNTS's Sign-ups screen, a lazy chunk, for the owner only.
const SignupsPage = lazy(withAreas(() => import('../accounts/SignupsPage').then((m) => ({ default: m.SignupsPage })), ['accounts']));
// FR-UI-18: the observability page, a lazy chunk, for the owner only.
const ObservabilityPage = lazy(
  withAreas(() => import('./observability/ObservabilityPage').then((m) => ({ default: m.ObservabilityPage })), ['app/observability']),
);

// WEB-FRESH (paired change): the freshness card's lazy route, linked from "Your sources" and the course menu
// (FR-FRESHUI-8); the id rule is the entry links' own, so every link resolves to the card.
const FreshnessPage = lazy(withAreas(() => import('../fresh/FreshnessPage').then((m) => ({ default: m.FreshnessPage })), ['fresh']));
// WEB-MANAGE FR-MANAGE-6: /settings, a lazy chunk with its own catalogues.
const SettingsPage = lazy(withAreas(() => import('../manage/SettingsPage').then((m) => ({ default: m.SettingsPage })), ['manage', 'accounts', 'kb']));
// WEB-SESSION FR-SESSION-4: the home at `/`, a lazy chunk with the `session` catalogues (WEB-UI session_revision).
// WEB-SESSION FR-SESSION-4, -7, -8, -12 and -13 (WEB-UI session_revision): the home, the recall deck, the review route,
// habit setup and progress share one lazy chunk, with the `session` catalogues.
const SessionPages = lazy(withAreas(() => import('../session/pages').then((m) => ({ default: m.SessionPages })), ['session']));
type SessionPageName = 'home' | 'recall' | 'habit' | 'progress' | 'review';
// FR-UI-34: WEB-KB's G2 concept review, a lazy chunk with its own catalogues, for the owner only.
const ConceptsPage = lazy(withAreas(() => import('../kb/ConceptsPage').then((m) => ({ default: m.ConceptsPage })), ['kb']));
// WEB-UI FR-UI-37: WEB-KB's knowledge pages, lazy chunks with the kb catalogues. Ids reach each page as raw path strings.
const KnowledgeSectorsPage = lazy(withAreas(() => import('../kb/SectorsPage').then((m) => ({ default: m.SectorsPage })), ['kb']));
const KnowledgeSectorPage = lazy(withAreas(() => import('../kb/SectorPage').then((m) => ({ default: m.SectorPage })), ['kb']));
const KnowledgeFindingPage = lazy(withAreas(() => import('../kb/FindingPage').then((m) => ({ default: m.FindingPage })), ['kb']));
const KnowledgeReviewPage = lazy(withAreas(() => import('../kb/ReviewPage').then((m) => ({ default: m.ReviewPage })), ['kb']));
const KnowledgeBookPickerPage = lazy(withAreas(() => import('../kb/BookPages').then((m) => ({ default: m.BookPickerPage })), ['kb']));
const KnowledgeBookPage = lazy(withAreas(() => import('../kb/BookPages').then((m) => ({ default: m.BookPage })), ['kb']));
// WEB-AUTHORING FR-AUTHORING-1 (WEB-UI FR-UI-38): the owner's G1 sector review and G2 lesson review, lazy chunks.
const SectorsPage = lazy(withAreas(() => import('../authoring/sectors/SectorsPage').then((m) => ({ default: m.SectorsPage })), ['authoring']));
const ReviewPage = lazy(withAreas(() => import('../authoring/review/ReviewPage').then((m) => ({ default: m.ReviewPage })), ['authoring']));

const useAppT = () => useT('app', en);

type LoadingKey =
  | 'loading.lessons'
  | 'loading.lesson'
  | 'loading.import'
  | 'loading.signups'
  | 'loading.freshness'
  | 'loading.observability'
  | 'loading.settings'
  | 'loading.concepts'
  | 'loading.goal'
  | 'loading.knowledge'
  | 'loading.sector'
  | 'loading.finding'
  | 'loading.review'
  | 'loading.book'
  | 'loading.authoring';

function Loading({ label }: { label: LoadingKey }) {
  const t = useAppT();
  return (
    <div>
      {/* FR-UI-11: no aria-busy, which would silence the status. */}
      <p role="status" className="visually-hidden">
        {t(label)}
      </p>
      <div aria-hidden="true">
        <Skeleton.Root>
          <Skeleton.Item variant="text" width="60%" />
          <Skeleton.Item variant="text" width="80%" />
          <Skeleton.Item variant="text" width="40%" />
        </Skeleton.Root>
      </div>
    </div>
  );
}

/** FR-UI-11: the first Tab stop; following it focuses the shell's single `main`. */
function SkipLink() {
  const t = useAppT();
  return (
    <a
      className="skip-link"
      href="#content"
      onClick={() => {
        const main = document.getElementById('content');
        if (main) window.setTimeout(() => main.focus({ preventScroll: true }), 0);
      }}
    >
      {t('shell.skip')}
    </a>
  );
}

const lessonOf = (path: string): string | null => {
  const m = /^\/lessons\/([^/?#]+)/.exec(path);
  if (!m) return null;
  try {
    return decodeURIComponent(m[1]!);
  } catch {
    return null;
  }
};

function Shell() {
  const shell = useContext(ShellContext);
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const [firstPath] = useState(pathname);
  const bad = Boolean(shell?.badFirstPath) && pathname === firstPath;
  const current = lessonOf(pathname);
  return (
    <>
      <SkipLink />
      {shell ? (
        <Header displayName={shell.displayName} owner={shell.owner} path={pathname} currentLesson={current} onSignOut={shell.onSignOut} />
      ) : null}
      <div className="shell">
        <aside className="shell-sidebar">
          <CourseSidebar key={current ?? '-'} current={current} prefix="sidebar" />
        </aside>
        <main id="content" tabIndex={-1}>
          {bad ? (
            <NotFound />
          ) : (
            <Suspense fallback={<Loading label="loading.lessons" />}>
              <Outlet />
            </Suspense>
          )}
        </main>
      </div>
    </>
  );
}

/** The home at `/` (WEB-SESSION FR-SESSION-4): a lazy chunk with the `session` catalogues. The owner's first-run decision
 * (FR-UI-13) is made inside it, before it renders its step. */

function ListPage() {
  const { api } = useServices();
  const q = useQuery(queries(api).lessons());
  const hash = useRouterState({ select: (s) => s.location.hash });
  const focusCourse = hash.startsWith('course-') ? hash.slice('course-'.length) : null;
  const t = useAppT();
  const { formatLocale } = useLocale();
  return (
    <div className="page">
      <h1>{t('list.title')}</h1>
      {q.isPending ? (
        <Loading label="loading.lessons" />
      ) : q.isError ? (
        <StateBlock
          tone="danger"
          icon={<WarningIcon size={20} />}
          title={t('list.error.title')}
          actions={
            <Button variant="outline" color="neutral" onClick={() => void q.refetch()}>
              {t('list.retry')}
            </Button>
          }
        >
          <p className="muted">{t('list.error.body')}</p>
        </StateBlock>
      ) : (
        <LessonList lessons={q.data.lessons} locale={formatLocale} focusCourse={focusCourse} />
      )}
    </div>
  );
}

const rootRoute = createRootRoute({ component: Shell, notFoundComponent: NotFound });

// WEB-UI FR-UI-3 (session revision): `/#course-<id>` (the course links of WEB-NOTEBOOK and WEB-MANAGE) moves to
// `/lessons#course-<id>` by a history replace; the home (the lazy chunk) makes that replace.
const indexRoute = createRoute({ getParentRoute: () => rootRoute, path: '/', component: () => <SessionPages page="home" /> });

const lessonsRoute = createRoute({ getParentRoute: () => rootRoute, path: '/lessons', component: ListPage });

// WEB-SESSION FR-SESSION-7, -12 and -13: the recall deck, habit setup and progress, for every signed-in user.
// The recall deck, habit setup and progress: one page each of the session chunk, for every signed-in user.
const sessionRoute = (path: string, page: SessionPageName) =>
  createRoute({ getParentRoute: () => rootRoute, path, component: () => <SessionPages page={page} /> });
const recallRoute = sessionRoute('/recall', 'recall');
const habitRoute = sessionRoute('/habit', 'habit');
const progressRoute = sessionRoute('/progress', 'progress');

// WEB-SESSION FR-SESSION-8: the review route; its page checks the route id (a bad id is not-found, with no request).
const sessionReviewRoute = sessionRoute('/review/$routeId', 'review');

const lessonRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/lessons/$lessonId',
  component: function LessonRoute() {
    const { lessonId } = lessonRoute.useParams();
    if (!isLessonId(lessonId)) return <NotFound />;
    return (
      <Suspense
        fallback={
          <div className="page">
            <Loading label="loading.lesson" />
          </div>
        }
      >
        {/* Keyed by the lesson: the router keeps the component across a param change, and a session, the pinned revision and
            the counts belong to one lesson (code review round 2, finding 10). */}
        <LessonPage key={lessonId} lessonId={lessonId} />
      </Suspense>
    );
  },
});

// FR-UI-12: the owner's import page; anyone else sees not-found.
const importRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/import',
  component: function ImportRoute() {
    const { api } = useServices();
    const me = useQuery(queries(api).me());
    if (me.isPending) return null;
    if (me.data?.role !== 'owner') return <NotFound />;
    return (
      <Suspense
        fallback={
          <div className="page">
            <Loading label="loading.import" />
          </div>
        }
      >
        <ImportPage />
      </Suspense>
    );
  },
});

const signupsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/signups',
  component: function SignupsRoute() {
    const { api } = useServices();
    const me = useQuery(queries(api).me());
    // A non-owner gets not-found without any request to the sign-up routes (FR-UI-14).
    if (me.data?.role !== 'owner') return <NotFound />;
    return (
      <Suspense
        fallback={
          <div className="page">
            <Loading label="loading.signups" />
          </div>
        }
      >
        <SignupsPage />
      </Suspense>
    );
  },
});

const freshnessRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/materials/$materialId/freshness',
  component: function FreshnessRoute() {
    const { materialId } = freshnessRoute.useParams();
    if (!isMaterialId(materialId)) return <NotFound />;
    return (
      <Suspense
        fallback={
          <div className="page">
            <Loading label="loading.freshness" />
          </div>
        }
      >
        <FreshnessPage materialId={materialId} />
      </Suspense>
    );
  },
});

const observabilityRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/observability',
  component: function ObservabilityRoute() {
    const { api } = useServices();
    const me = useQuery(queries(api).me());
    // A non-owner gets not-found without any request to /api/obs/* (FR-UI-18).
    if (me.data?.role !== 'owner') return <NotFound />;
    return (
      <Suspense
        fallback={
          <div className="page">
            <Loading label="loading.observability" />
          </div>
        }
      >
        <ObservabilityPage />
      </Suspense>
    );
  },
});

const conceptsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/concepts',
  component: function ConceptsRoute() {
    const { api } = useServices();
    const me = useQuery(queries(api).me());
    // A non-owner gets not-found without any request to /api/kb/* (FR-UI-34).
    if (me.data?.role !== 'owner') return <NotFound />;
    return (
      <Suspense
        fallback={
          <div className="page">
            <Loading label="loading.concepts" />
          </div>
        }
      >
        <ConceptsPage />
      </Suspense>
    );
  },
});

// WEB-UI FR-UI-37: the six knowledge routes. Every signed-in role reaches the map, sector, finding and review pages; the
// book routes are the owner's (a learner gets the not-found view, with no request to /api/materials or /api/kb/turned).
type Params = Record<string, string | undefined>;
/** One knowledge route: its lazy page, with its loading label; `owner` routes answer a learner with not-found. */
const knowledgeRoute = (path: string, label: LoadingKey, page: (p: Params) => ReactNode, owner = false) =>
  createRoute({
    getParentRoute: () => rootRoute,
    path,
    component: function KnowledgeRoute() {
      const { api } = useServices();
      const me = useQuery(queries(api).me());
      const params = useParams({ strict: false }) as Params;
      if (owner && me.data?.role !== 'owner') return <NotFound />;
      return (
        <Suspense
          fallback={
            <div className="page">
              <Loading label={label} />
            </div>
          }
        >
          {page(params)}
        </Suspense>
      );
    },
  });
const knowledgeRoutes = [
  knowledgeRoute('/knowledge', 'loading.knowledge', () => <KnowledgeSectorsPage />),
  // The splat is the raw rest of the path (it may hold `/`); the page checks it (WEB-KB FR-KBUI-6).
  knowledgeRoute('/knowledge/sectors/$', 'loading.sector', (p) => <KnowledgeSectorPage id={p._splat ?? ''} />),
  knowledgeRoute('/knowledge/findings/$findingId', 'loading.finding', (p) => <KnowledgeFindingPage findingId={p.findingId ?? ''} />),
  knowledgeRoute('/knowledge/review', 'loading.review', () => <KnowledgeReviewPage />),
  knowledgeRoute('/knowledge/book', 'loading.book', () => <KnowledgeBookPickerPage />, true),
  knowledgeRoute('/knowledge/book/$material', 'loading.book', (p) => <KnowledgeBookPage material={p.material ?? ''} />, true),
];

// WEB-MANAGE FR-MANAGE-6 (paired FR-UI-3 change): the settings page, for every signed-in user, a lazy chunk.
const settingsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/settings',
  component: function SettingsRoute() {
    return (
      <Suspense
        fallback={
          <div className="page">
            <Loading label="loading.settings" />
          </div>
        }
      >
        <SettingsPage />
      </Suspense>
    );
  },
});

// FR-UI-35: the goal page; a course id outside the lesson-id pattern renders not-found with no /api/goal request.
const goalRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/courses/$courseId/goal',
  component: function GoalRoute() {
    const { courseId } = goalRoute.useParams();
    if (!isLessonId(courseId)) return <NotFound />;
    return (
      <Suspense
        fallback={
          <div className="page">
            <Loading label="loading.goal" />
          </div>
        }
      >
        <GoalPage key={courseId} courseId={courseId} />
      </Suspense>
    );
  },
});

// WEB-AUTHORING FR-AUTHORING-1: the G1 sector review; a learner, or a course id outside the lesson-id pattern, gets
// not-found with no /api/courses request.
const sectorsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/courses/$courseId/sectors',
  component: function SectorsRoute() {
    const { courseId } = sectorsRoute.useParams();
    const { api } = useServices();
    const me = useQuery(queries(api).me());
    if (me.data?.role !== 'owner' || !isLessonId(courseId)) return <NotFound />;
    return (
      <Suspense
        fallback={
          <div className="page">
            <Loading label="loading.authoring" />
          </div>
        }
      >
        <SectorsPage key={courseId} courseId={courseId} />
      </Suspense>
    );
  },
});

// WEB-AUTHORING FR-AUTHORING-1: the G2 lesson review; the same owner-only and id rules, for a compile run's id.
const reviewRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/compiles/$runId/review',
  component: function ReviewRoute() {
    const { runId } = reviewRoute.useParams();
    const { api } = useServices();
    const me = useQuery(queries(api).me());
    if (me.data?.role !== 'owner' || !isLessonId(runId)) return <NotFound />;
    return (
      <Suspense
        fallback={
          <div className="page">
            <Loading label="loading.authoring" />
          </div>
        }
      >
        <ReviewPage key={runId} runId={runId} />
      </Suspense>
    );
  },
});

const routeTree = rootRoute.addChildren([
  indexRoute,
  lessonsRoute,
  recallRoute,
  habitRoute,
  progressRoute,
  sessionReviewRoute,
  lessonRoute,
  importRoute,
  signupsRoute,
  observabilityRoute,
  freshnessRoute,
  settingsRoute,
  conceptsRoute,
  goalRoute,
  ...knowledgeRoutes,
  sectorsRoute,
  reviewRoute,
]);

export const createAppRouter = (history: RouterHistory) => {
  const router = createRouter({ routeTree, history, defaultNotFoundComponent: NotFound });
  // WEB-SESSION FR-SESSION-14: an in-app navigation to another path (not the first load) restarts the first-action window
  // where the navigation starts.
  router.subscribe('onBeforeNavigate', (e) => {
    if (e.fromLocation !== undefined && e.pathChanged) navigated();
  });
  return router;
};

/** True when a raw path addresses the lesson route with an id outside the pattern (checked before routing, since a
 * router may normalise `..`). */
export const isBadLessonPath = (path: string): boolean => {
  const m = /^\/lessons\/([^/?#]*)/.exec(path);
  if (!m) return false;
  let id: string;
  try {
    id = decodeURIComponent(m[1] ?? '');
  } catch {
    return true;
  }
  return !isLessonId(id);
};

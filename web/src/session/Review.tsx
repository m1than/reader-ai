// WEB-SESSION FR-SESSION-8: review routes. The home offers one (its Start runs inline when the first served item is not
// a graph item, else the learner goes to the route view); the route view at `/review/<route_id>` shows the route, Start
// opens the review session, and the served items come one at a time, each from its own revision, with Next after its
// outcome. The route view takes over the home's open session when the learner goes on from the home.
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { ApiError } from '../app/api';
import { useT } from '../ui/i18n';
import * as sapi from './api';
import { errorKey } from './codes';
import type { OpenBody, RouteRow, ServedRow, SessionBody } from './api';
import { typeOf } from './cells';
import { checksOf, CheckItem, ServedChecks, type RevisionSource } from './checks';
import { useCourse } from './course';
import { declineRoute } from './Disputes';
import type { LearnerEvent, PostReply } from './events';
import en from './messages.en';
import { usePageHide } from './leave';
import { poster } from './post';
import { dropRenewal, holdRenewal } from './session';
import type { Outcome } from '../notebook/answer-controls';

export interface ReviewApi {
  routes?: (courseId: string | undefined) => Promise<{ routes: RouteRow[] }>;
  openSession: (body: OpenBody) => Promise<SessionBody>;
  postEvent: (event: LearnerEvent) => Promise<PostReply>;
  revision?: RevisionSource;
  /** Ends a session the view holds (FR-SESSION-2, FR-SESSION-10). */
  endSession?: (sessionId: string, init?: { keepalive?: boolean }) => Promise<unknown>;
}

/** The open session a review view takes over (the home's, or a started one), with the items already answered. */
export interface Takeover {
  session_id: string;
  served: readonly ServedRow[];
  answered: readonly string[];
}

// The home hands its open review session to the route view it navigates to (keyed by the route id).
const handedOff = new Map<string, Takeover>();
const handOff = (routeId: string, takeover: Takeover): void => {
  handedOff.set(routeId, takeover);
};
/** The session the home handed over for this route, once. */
export const takeHandOff = (routeId: string): Takeover | undefined => {
  const hand = handedOff.get(routeId);
  handedOff.delete(routeId);
  return hand;
};

/** The answer type of a served item, read from its own revision (a served row carries none; FR-SESSION-8). Undefined when
 * no revision source is given or the item is not in the revision. */
export const servedType = async (api: ReviewApi, row: ServedRow): Promise<string | undefined> => {
  if (!api.revision) return undefined;
  const body = await api.revision(row.lesson_id, row.revision_sha256).catch(() => null);
  return body ? typeOf(body, row.cell_id, row.item_id) : undefined;
};

/** The review items in served order, one at a time. `firstType` is the first item's answer type when the home started
 * the review in place: a number or exact first item takes focus, so the answer is the second interaction (VEC-SESSION-2). */
function ReviewItems({ takeover, api, firstType, onDone }: { takeover: Takeover; api: ReviewApi; firstType?: string | undefined; onDone: () => void }) {
  const t = useT('session', en);
  const [answered, setAnswered] = useState<readonly string[]>(takeover.answered);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const current = takeover.served.find((s) => !answered.includes(s.serve_id));
  const session = { session_id: takeover.session_id };
  useEffect(() => {
    if (current === undefined) onDone();
  }, [current, onDone]);
  if (current === undefined) return null;
  const first = current.serve_id === takeover.served[0]?.serve_id;
  return (
    <section aria-label={t('review.region')}>
      <CheckItem
        key={current.serve_id}
        check={current}
        session={session}
        postEvent={api.postEvent}
        revision={api.revision}
        type={first ? firstType : undefined}
        onOutcome={setOutcome}
        autoFocus={first && (firstType === 'number' || firstType === 'exact')}
      />
      {outcome !== null ? (
        <button
          type="button"
          onClick={() => {
            setAnswered((a) => [...a, current.serve_id]);
            setOutcome(null);
          }}
        >
          {t('review.next')}
        </button>
      ) : null}
    </section>
  );
}

/** The route view: the route, Start, the items, and the done state once the route is no longer offered. */
export function ReviewRoute({
  routeId,
  api,
  courseId,
  takeOver,
  firstType,
}: {
  routeId: string;
  api: ReviewApi;
  courseId?: string | undefined;
  takeOver?: Takeover | undefined;
  /** The first item's answer type, read by the home before it rendered the items in place. */
  firstType?: string | undefined;
}) {
  const t = useT('session', en);
  const [route, setRoute] = useState<RouteRow | null | undefined>(undefined);
  const [session, setSession] = useState<Takeover | null>(takeOver ?? null);
  const [finished, setFinished] = useState(false);
  const [declining, setDeclining] = useState<SessionBody | null>(null);
  const [declined, setDeclined] = useState(false);
  // The session this view holds until it is ended (FR-SESSION-2): a take-over view holds the home's.
  const held = useRef<string | null>(takeOver?.session_id ?? null);
  const mounted = useRef(false);
  const endTimer = useRef<number | undefined>(undefined);

  // FR-SESSION-3: a post refused `session_ended` opens a new session for the same route, once however many posts ask (the
  // one-renewal bound is withRenewal's); the view then holds, and at its end ends, the new one.
  // The decline's session is a lesson session on the route's first lesson (FR-SESSION-9): it is renewed as such, without
  // posting the decline again.
  const hold = (id: string, body: (sessionId: string) => OpenBody = (session_id) => ({ session_id, route_id: routeId })) =>
    holdRenewal({ session_id: id }, async (ended) => {
      if (held.current !== ended || !api.openSession) return null;
      try {
        const next = await api.openSession(body(crypto.randomUUID()));
        if (held.current !== ended) {
          // The view let go of the ended session while the open was in flight: the new one is ended at once.
          void api.endSession?.(next.session_id, { keepalive: true });
          return null;
        }
        held.current = next.session_id;
        return next;
      } catch {
        return null;
      }
    });
  const end = (keepalive: boolean) => {
    const id = held.current;
    held.current = null;
    if (id !== null) dropRenewal(id);
    if (id === null || !api.endSession) return;
    if (keepalive) void api.endSession(id, { keepalive: true });
    else void api.endSession(id);
  };

  // The end on leaving waits one turn, so a StrictMode remount (the same view set up again at once) keeps its session.
  useEffect(() => {
    mounted.current = true;
    window.clearTimeout(endTimer.current);
    if (held.current !== null) hold(held.current);
    return () => {
      mounted.current = false;
      endTimer.current = window.setTimeout(() => end(true), 0);
    };
    // The view's calls are fixed for its life (the api object and the session it holds are read through refs).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // A reload or a closed tab never runs the unmount timer: pagehide ends the held session (FR-SESSION-2), after the posts.
  usePageHide(() => end(true));

  // The route is read once per view; a take-over view has its session already and reads nothing.
  useEffect(() => {
    if (takeOver || !api.routes) return;
    let alive = true;
    void api.routes(courseId).then((r) => {
      if (alive) setRoute(r.routes.find((x) => x.id === routeId) ?? null);
    });
    return () => {
      alive = false;
    };
  }, [routeId, courseId, takeOver, api]);

  // Start and Decline each open a session: while one runs, both buttons are disabled (a second click opened a second session).
  const [running, setRunning] = useState(false);
  // A refused open or decline shows the refusal's catalogue text (as the home's Start does) and enables the buttons again.
  const [message, setMessage] = useState('');
  const refused = (e: unknown) => {
    if (mounted.current) setMessage(t(errorKey(e instanceof ApiError ? e.code : 'generic')));
  };
  const start = async () => {
    setRunning(true);
    setMessage('');
    try {
      const opened = await api.openSession({ session_id: crypto.randomUUID(), route_id: routeId });
      held.current = opened.session_id;
      hold(opened.session_id);
      // Left while the open was in flight: the session is ended at once.
      if (!mounted.current) end(true);
      setSession({ session_id: opened.session_id, served: opened.served, answered: [] });
    } catch (e) {
      refused(e);
    } finally {
      if (mounted.current) setRunning(false);
    }
  };

  // Decline (FR-SESSION-9): the decline's session shows its served checks, and "Not now" ends it.
  const decline = async () => {
    if (!route) return;
    setRunning(true);
    setMessage('');
    try {
      const opened = await declineRoute({ route: { route_id: route.id, items: route.items }, api });
      if (opened === null) return setDeclined(true);
      held.current = opened.session_id;
      const lesson = route.items[0]?.lesson_id;
      if (lesson !== undefined) hold(opened.session_id, (session_id) => ({ session_id, lesson_id: lesson }));
      if (!mounted.current) end(true);
      setDeclining(opened);
    } catch (e) {
      refused(e);
    } finally {
      if (mounted.current) setRunning(false);
    }
  };

  if (declining !== null) {
    return (
      <section aria-label={t('review.region')}>
        <ServedChecks checks={checksOf(declining)} session_id={declining.session_id} postEvent={api.postEvent} revision={api.revision} />
        <button
          type="button"
          onClick={() => {
            end(false);
            setDeclining(null);
            setDeclined(true);
          }}
        >
          {t('dispute.not_now')}
        </button>
      </section>
    );
  }
  if (finished || declined) return <p>{t('review.done')}</p>;
  if (session !== null) {
    return (
      <ReviewItems
        takeover={session}
        api={api}
        firstType={firstType}
        onDone={() => {
          setFinished(true);
          end(false);
        }}
      />
    );
  }
  if (route === undefined) return null;
  if (route === null) return <p>{t('review.done')}</p>;
  return (
    <section aria-label={t('review.region')}>
      <p>{t('review.minutes', { minutes: route.minutes })}</p>
      {route.optional ? <p className="muted">{t('review.optional')}</p> : null}
      {message === '' ? null : <p role="status">{message}</p>}
      <button type="button" onClick={() => void start()} disabled={running}>
        {t('review.start')}
      </button>
      {route.optional ? (
        <button type="button" onClick={() => void decline()} disabled={running}>
          {t('review.decline')}
        </button>
      ) : null}
    </section>
  );
}

/** The route view's calls: api.ts over the module's poster. */
export const reviewApi: ReviewApi = {
  routes: (courseId) => sapi.getRoutes(courseId ?? ''),
  openSession: sapi.openSession,
  postEvent: poster.post,
  revision: sapi.getRevision,
  endSession: sapi.endSession,
};

/** The route view at `/review/<route_id>`: the course is the home's course; a session the home handed over is taken over. */
export function ReviewPage({ routeId }: { routeId: string }) {
  const t = useT('session', en);
  const course = useCourse();
  const [hand] = useState(() => takeHandOff(routeId));
  if (!course.ready) return <p role="status">{t('home.loading')}</p>;
  return <ReviewRoute routeId={routeId} api={reviewApi} courseId={course.courseId ?? undefined} takeOver={hand} />;
}

/**
 * The home's Start (FR-SESSION-8): opens the review session. In place, when the first served item is not a graph item,
 * the items render where the step is; otherwise the session is handed to the route view and the learner navigates there.
 */
export async function startReview({
  routeId,
  api,
  inPlace,
  navigate,
  alive,
}: {
  routeId: string;
  api: ReviewApi;
  inPlace: boolean;
  navigate?: ((to: string) => void) | undefined;
  /** False once the caller's view was left while the open was in flight: the opened session is ended (FR-SESSION-2), and
   * nothing is handed over or navigated. */
  alive?: (() => boolean) | undefined;
}): Promise<ReactNode> {
  const opened = await api.openSession({ session_id: crypto.randomUUID(), route_id: routeId });
  const takeover: Takeover = { session_id: opened.session_id, served: opened.served, answered: [] };
  const first = opened.served[0];
  const firstType = first === undefined ? undefined : await servedType(api, first);
  if (alive && !alive()) {
    void api.endSession?.(opened.session_id, { keepalive: true });
    return null;
  }
  if (inPlace && first !== undefined && firstType !== 'graph') {
    return <ReviewRoute routeId={routeId} api={api} takeOver={takeover} firstType={firstType} />;
  }
  handOff(routeId, takeover);
  navigate?.(`/review/${routeId}`);
  return null;
}

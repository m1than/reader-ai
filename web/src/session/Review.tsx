// WEB-SESSION FR-SESSION-8: review routes. The home offers one (its Start runs inline when the first served item is not
// a graph item, else the learner goes to the route view); the route view at `/review/<route_id>` shows the route, Start
// opens the review session, and the served items come one at a time, each from its own revision, with Next after its
// outcome. The route view takes over the home's open session when the learner goes on from the home.
import { useEffect, useState, type ReactNode } from 'react';
import { useT } from '../ui/i18n';
import * as sapi from './api';
import type { OpenBody, RouteRow, ServedRow, SessionBody } from './api';
import { CheckItem, type RevisionSource } from './checks';
import { useCourse } from './course';
import { declineRoute } from './Disputes';
import type { LearnerEvent, PostReply } from './events';
import en from './messages.en';
import { poster } from './post';
import type { Outcome } from '../notebook/answer-controls';

export interface ReviewApi {
  routes?: (courseId: string | undefined) => Promise<{ routes: RouteRow[] }>;
  openSession: (body: OpenBody) => Promise<SessionBody>;
  postEvent: (event: LearnerEvent) => Promise<PostReply>;
  revision?: RevisionSource;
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

/** The review items in served order, one at a time. `focusFirst` (the home's in-place start) focuses a number or exact
 * field, so the answer is the second interaction (VEC-SESSION-2). */
function ReviewItems({ takeover, api, focusFirst, onDone }: { takeover: Takeover; api: ReviewApi; focusFirst: boolean; onDone: () => void }) {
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
        onOutcome={setOutcome}
        autoFocus={focusFirst && first && (current.type === 'number' || current.type === 'exact')}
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
  focusFirst = false,
}: {
  routeId: string;
  api: ReviewApi;
  courseId?: string | undefined;
  takeOver?: Takeover | undefined;
  focusFirst?: boolean | undefined;
}) {
  const t = useT('session', en);
  const [route, setRoute] = useState<RouteRow | null | undefined>(undefined);
  const [session, setSession] = useState<Takeover | null>(takeOver ?? null);
  const [finished, setFinished] = useState(false);
  const [declined, setDeclined] = useState(false);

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

  const start = async () => {
    const opened = await api.openSession({ session_id: crypto.randomUUID(), route_id: routeId });
    setSession({ session_id: opened.session_id, served: opened.served, answered: [] });
  };

  const decline = async () => {
    if (route) await declineRoute({ route: { route_id: route.id, items: route.items }, api });
    setDeclined(true);
  };

  if (finished || declined) return <p>{t('review.done')}</p>;
  if (session !== null) return <ReviewItems takeover={session} api={api} focusFirst={focusFirst} onDone={() => setFinished(true)} />;
  if (route === undefined) return null;
  if (route === null) return <p>{t('review.done')}</p>;
  return (
    <section aria-label={t('review.region')}>
      <p>{t('review.minutes', { minutes: route.minutes })}</p>
      {route.optional ? <p className="muted">{t('review.optional')}</p> : null}
      <button type="button" onClick={() => void start()}>
        {t('review.start')}
      </button>
      {route.optional ? (
        <button type="button" onClick={() => void decline()}>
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
}: {
  routeId: string;
  api: ReviewApi;
  inPlace: boolean;
  navigate?: ((to: string) => void) | undefined;
}): Promise<ReactNode> {
  const opened = await api.openSession({ session_id: crypto.randomUUID(), route_id: routeId });
  const takeover: Takeover = { session_id: opened.session_id, served: opened.served, answered: [] };
  const first = opened.served[0];
  if (inPlace && first !== undefined && first.type !== 'graph') {
    return <ReviewRoute routeId={routeId} api={api} takeOver={takeover} focusFirst />;
  }
  handOff(routeId, takeover);
  navigate?.(`/review/${routeId}`);
  return null;
}

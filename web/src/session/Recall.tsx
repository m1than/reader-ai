// WEB-SESSION FR-SESSION-7: the recall deck (WEB-UI `/recall`). One card at a time, in the server's order. The deck holds
// one lesson session at a time: a card of another lesson ends the open session and opens one on its lesson. The counts
// are the server's. An `item_unknown` card is skipped with its catalogue line and stays due.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useT } from '../ui/i18n';
import type { Outcome } from '../notebook/answer-controls';
import * as sapi from './api';
import { getRevision, type CardRow, type CardsBody, type DueBody, type OpenBody, type SessionBody } from './api';
import { checksOf, ServedChecks, type RevisionSource } from './checks';
import { CloseSession, type SessionCounts } from './Close';
import { faceOf } from './cells';
import { errorKey } from './codes';
import { useCourse } from './course';
import { buildEvent, type LearnerEvent, type PostResult } from './events';
import en from './messages.en';
import { usePageHideLeave } from './leave';
import { flushPosts, poster } from './post';
import { RATINGS, type Rating } from './entry';
import { createLessonSessions, statused, type LessonSessions } from './session';

/** The deck's calls: api.ts, with the module's poster. */
const deckApi: DeckApi = {
  due: sapi.getDue,
  cards: sapi.getCards,
  openSession: sapi.openSession,
  endSession: sapi.endSession,
  postEvent: poster.post,
  revision: getRevision,
  flush: flushPosts,
};

/** The recall deck at `/recall`, for the course the home studies. */
export function RecallPage() {
  const t = useT('session', en);
  const course = useCourse();
  const plan = useQuery({
    queryKey: ['session', 'plan', course.courseId],
    queryFn: () => sapi.getHabitPlan(course.courseId!),
    enabled: course.courseId !== null,
  });
  if (!course.ready) return <p role="status">{t('home.loading')}</p>;
  if (course.courseId === null) return <p>{t('recall.no_course')}</p>;
  return <RecallDeck courseId={course.courseId} api={deckApi} studiedToday={plan.data?.studied_today ?? false} />;
}

/** The calls the deck makes: the route functions of api.ts, or their test doubles. */
export interface DeckApi {
  due: (courseId: string) => Promise<DueBody>;
  cards: (courseId: string) => Promise<CardsBody>;
  openSession: (body: OpenBody) => Promise<SessionBody>;
  endSession: (sessionId: string, init?: { keepalive?: boolean }) => Promise<unknown>;
  postEvent: (event: LearnerEvent) => Promise<PostResult>;
  revision?: RevisionSource;
  /** Sends the queued posts (FR-SESSION-10: Close flushes before the end call). */
  flush?: () => Promise<void>;
}

interface Face {
  front: string;
  back: string;
}

export function RecallDeck({ courseId, api, studiedToday = false }: { courseId: string; api: DeckApi; studiedToday?: boolean | undefined }) {
  const t = useT('session', en);
  const [due, setDue] = useState<DueBody | null>(null);
  const [nextDue, setNextDue] = useState<string | null>(null);
  const [done, setDone] = useState<ReadonlySet<string>>(new Set());
  const [revealed, setRevealed] = useState(false);
  const [message, setMessage] = useState('');
  const [faces, setFaces] = useState<Readonly<Record<string, Face>>>({});
  const [opened, setOpened] = useState<SessionBody | null>(null);
  // What Close counts (FR-SESSION-10): this session's ratings, its cells with a rating, and its served checks.
  const [ratings, setRatings] = useState<readonly Rating[]>([]);
  const [ratedCells, setRatedCells] = useState<ReadonlySet<string>>(new Set());
  const [answers, setAnswers] = useState(0);
  const [answered, setAnswered] = useState<readonly string[]>([]);
  const [closed, setClosed] = useState(false);
  const firstRating = useRef<HTMLButtonElement>(null);
  const reveal = useRef<HTMLButtonElement>(null);
  // A session is ended once: the deck's own ends and Close's end share this guard (an ended id is not sent again).
  const ended = useRef(new Set<string>());
  const endOnce = useCallback(
    (sessionId: string, init?: { keepalive?: boolean }): Promise<unknown> => {
      if (ended.current.has(sessionId)) return Promise.resolve(undefined);
      ended.current.add(sessionId);
      return init === undefined ? api.endSession(sessionId) : api.endSession(sessionId, init);
    },
    [api],
  );

  const sessions: LessonSessions = useMemo(
    () =>
      createLessonSessions({
        api: { openSession: statused(api.openSession), endSession: statused(endOnce) },
        newId: () => crypto.randomUUID(),
      }),
    [api, endOnce],
  );

  // FR-SESSION-2: leaving the deck ends its session (an open still in flight is ended once it opens).
  useEffect(() => () => void sessions.leave(), [sessions]);
  usePageHideLeave(sessions);

  useEffect(() => {
    let alive = true;
    void api.due(courseId).then((d) => {
      if (alive) setDue(d);
    });
    return () => {
      alive = false;
    };
  }, [api, courseId]);

  const current: CardRow | null = due?.cards.find((c) => !done.has(c.cell_id)) ?? null;
  const currentLesson = current?.lesson_id ?? null;
  const currentCell = current?.cell_id ?? null;

  // One session at a time: reaching a card of another lesson ends the open session and opens one on its lesson. The
  // session's served checks show before the card (FR-SESSION-7, FR-SESSION-18).
  useEffect(() => {
    if (currentLesson === null) return;
    let alive = true;
    setOpened(null);
    void sessions.endUnless(currentLesson);
    void sessions.open(currentLesson).then((body) => {
      if (alive) setOpened(body);
    });
    return () => {
      alive = false;
    };
  }, [sessions, currentLesson]);

  // The card's face comes from its own revision (cached per sha256 by api.ts); a failed read leaves the face empty.
  useEffect(() => {
    if (!current || faces[current.cell_id]) return;
    let alive = true;
    (api.revision ?? getRevision)(current.lesson_id, current.revision_sha256)
      .then((body) => {
        const face = faceOf(body, current.cell_id);
        if (face && alive) setFaces((f) => ({ ...f, [current.cell_id]: face }));
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [api, current, faces]);

  useEffect(() => {
    if (revealed) firstRating.current?.focus();
    else if (currentCell !== null) reveal.current?.focus();
  }, [revealed, currentCell]);

  // The server lists no due card: the deck names the next due day from the server's cards (the earliest due of the listed
  // rated cards). A deck emptied by this visit's skips reads "nothing more is due this time" and asks nothing more.
  const serverEmpty = due !== null && due.cards.length === 0;
  useEffect(() => {
    if (!serverEmpty || nextDue !== null) return;
    let alive = true;
    void api.cards(courseId).then((c) => {
      const dates = c.cards.map((card) => card.due).sort();
      if (alive && dates[0]) setNextDue(dates[0]);
    });
    return () => {
      alive = false;
    };
  }, [api, courseId, serverEmpty, nextDue]);

  const rate = async (rating: Rating) => {
    const open = sessions.current();
    if (!current || !open) return;
    const cell = current.cell_id;
    const result = await api.postEvent(buildEvent('recall_rating', { session_id: open.session_id, cell_id: cell, rating }));
    // A refused card (item_unknown: no longer in the pinned lesson revision) is skipped with its line and stays due.
    if (result.status === 'refused') setMessage(t(errorKey(result.code)));
    else {
      setRatings((r) => [...r, rating]);
      setRatedCells((s) => new Set([...s, cell]));
    }
    setDone((d) => new Set([...d, cell]));
    setRevealed(false);
    setNextDue(null);
    void api.due(courseId).then(setDue);
  };

  const face = current ? faces[current.cell_id] : undefined;
  const counts: SessionCounts = {
    answers,
    ratings: ratings.length,
    accuracy: ratings.length === 0 ? null : ratings.filter((r) => r !== 'again').length / ratings.length,
    cells: ratedCells.size,
    studiedToday,
  };

  return (
    <section aria-labelledby="recall-title" className="recall-deck">
      <h1 id="recall-title">{t('recall.title')}</h1>
      {due ? (
        <p role="status" aria-live="polite" aria-label={t('recall.counts_name')} className="muted">
          {t('recall.counts', { due: due.due_count, reviewed: due.reviewed_today })}
        </p>
      ) : null}
      {message ? <p role="status">{message}</p> : null}
      {opened !== null ? (
        <ServedChecks
          key={opened.session_id}
          checks={checksOf(opened)}
          session_id={opened.session_id}
          postEvent={api.postEvent}
          revision={api.revision}
          onAnswered={(serveId, outcome: Outcome) => {
            setAnswered((a) => [...a, serveId]);
            if (outcome === 'correct' || outcome === 'wrong') setAnswers((n) => n + 1);
          }}
        />
      ) : null}
      {current === null && due !== null && !closed ? (
        <p>{!serverEmpty ? t('recall.done_for_now') : nextDue === null ? t('recall.empty') : t('recall.next_due', { date: nextDue })}</p>
      ) : null}
      {current !== null && !closed ? (
        <div>
          <p className="recall-front">{face?.front ?? ''}</p>
          {revealed ? (
            <>
              <p className="recall-back">{face?.back ?? ''}</p>
              <div role="group" aria-label={t('recall.rate')} className="recall-ratings">
                {RATINGS.map((rating, i) => (
                  <button key={rating} type="button" ref={i === 0 ? firstRating : undefined} onClick={() => void rate(rating)}>
                    {t(`recall.rating.${rating}`)}
                  </button>
                ))}
              </div>
            </>
          ) : (
            <button type="button" ref={reveal} onClick={() => setRevealed(true)}>
              {t('recall.show')}
            </button>
          )}
        </div>
      ) : null}
      {opened !== null ? (
        <CloseSession
          key={opened.session_id}
          sessionId={opened.session_id}
          flush={api.flush ?? (() => Promise.resolve())}
          endSession={endOnce}
          counts={counts}
          unanswered={checksOf(opened)
            .filter((c) => !answered.includes(c.serve_id))
            .map((c) => ({ serve_id: c.serve_id, item_id: c.item_id }))}
          onClosed={() => setClosed(true)}
        />
      ) : null}
    </section>
  );
}

// WEB-SESSION FR-SESSION-4 and FR-SESSION-5: the home at `/` shows exactly one next step, its one primary control and the
// minutes; the habit, progress, recall and lesson links form a secondary row that is not a step. The course selection
// (useCourse) is shared with the recall deck, the review route and the progress page.
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useRouterState } from '@tanstack/react-router';
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { ApiError } from '../app/api';
import { errorKey } from './codes';
import { useT } from '../ui/i18n';
import * as sapi from './api';
import type { CardRow, HabitPlan, SessionBody } from './api';
import { ServedChecks, checksOf } from './checks';
import { FocusMode, readFocus } from './focus';
import { stepControl } from './first-action';
import { cellsOf, faceOf, type Cell } from './cells';
import { useCourse } from './course';
import { useFirstRun } from './firstRun';
import { RecallEntry, type RecallEntryProps } from './entry';
import en from './messages.en';
import { nextStep, type MinutesLine, type Step } from './next-step';
import { usePageHideLeave } from './leave';
import { poster } from './post';
import { pickLesson } from './resume';
import { createLessonSessions, statused, type LessonSessions } from './session';
import { reviewApi, startReview } from './Review';

/** A plan for a signed-in user with no course: the step is `none` and the plan's fields are not read. */
const NO_PLAN: HabitPlan = {
  day: '',
  intention: null,
  studied_today: false,
  missed_yesterday: false,
  plan: 'normal',
  minutes: null,
  entry: { kind: 'resume' },
};

function Minutes({ line }: { line: MinutesLine | null }) {
  const t = useT('session', en);
  if (line === null) return null;
  return <p className="muted">{line.two_minute ? t('home.two_minute', { minutes: line.minutes }) : t('home.minutes', { minutes: line.minutes })}</p>;
}

/** The recall step: the card's front and back come from its own revision (FR-SESSION-7), then the inline entry runs. */
function RecallStep({
  card,
  courseId,
  minutes,
  openLesson,
  onRated,
}: {
  card: CardRow;
  courseId: string;
  minutes: MinutesLine | null;
  openLesson: RecallEntryProps['openLesson'];
  onRated: () => void;
}) {
  const t = useT('session', en);
  const revision = useQuery({
    queryKey: ['session', 'revision', card.lesson_id, card.revision_sha256],
    queryFn: () => sapi.getRevision(card.lesson_id, card.revision_sha256),
  });
  const face = revision.data ? faceOf(revision.data, card.cell_id) : null;
  if (!face) return <p role="status" className="muted">{t('home.loading')}</p>;
  return (
    <>
      <RecallEntry
        card={{ lesson_id: card.lesson_id, cell_id: card.cell_id, front: face.front, back: face.back }}
        courseId={courseId}
        openLesson={openLesson}
        postEvent={poster.post}
        onRated={onRated}
      />
      <Minutes line={minutes} />
    </>
  );
}

/** The review step: Start opens the review session; its items render here, or the route view opens (startReview). */
function ReviewStep({ routeId, minutes }: { routeId: string; minutes: MinutesLine | null }) {
  const t = useT('session', en);
  const navigate = useNavigate();
  const [inline, setInline] = useState<ReactNode>(null);
  const [starting, setStarting] = useState(false);
  const [message, setMessage] = useState('');
  // A home left while Start is in flight: startReview ends the session it opened, and nothing is set or navigated.
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const start = async () => {
    setStarting(true);
    setMessage('');
    try {
      const node = await startReview({ routeId, api: reviewApi, inPlace: true, navigate: (to) => { stepControl(); void navigate({ to }); }, alive: () => alive.current });
      if (alive.current) setInline(node);
    } catch (e) {
      if (alive.current) setMessage(t(errorKey(e instanceof ApiError ? e.code : 'generic')));
    } finally {
      if (alive.current) setStarting(false);
    }
  };
  return (
    <>
      <p>{t('home.step.review')}</p>
      {message === '' ? null : <p role="status">{message}</p>}
      {inline === null ? (
        <button type="button" onClick={() => void start()} disabled={starting}>
          {t('home.button.review')}
        </button>
      ) : (
        inline
      )}
      <Minutes line={minutes} />
    </>
  );
}

/** FR-SESSION-6: the home ends its session when the next step names another lesson (a recall card of another lesson, or a
 * resume into one). A session still opening counts too (LessonSessions.endUnless). */
export function EndOtherLesson({ lessonId, sessions, onEnded }: { lessonId: string | null; sessions: LessonSessions; onEnded?: (() => void) | undefined }) {
  useEffect(() => {
    if (lessonId === null) return;
    void sessions.endUnless(lessonId).then((ended) => {
      if (ended) onEnded?.();
    });
  }, [lessonId, sessions, onEnded]);
  return null;
}

export function StepView({ step, courseId, openLesson, onRated }:{ step: Step; courseId: string | null; openLesson: RecallEntryProps['openLesson']; onRated: () => void }) {
  const t = useT('session', en);
  if (step.kind === 'recall') {
    // Keyed by the card: each card has its own entry, so a card of another lesson never reuses the last one's session.
    return (
      <RecallStep
        key={`${step.card.lesson_id}:${step.card.cell_id}`}
        card={step.card}
        courseId={step.course_id ?? courseId ?? ''}
        minutes={step.minutes_line}
        openLesson={openLesson}
        onRated={onRated}
      />
    );
  }
  if (step.kind === 'review') return <ReviewStep routeId={step.route_id} minutes={step.minutes_line} />;
  if (step.kind === 'resume') {
    return (
      <>
        <p>{t('home.step.resume')}</p>
        <Link
          to="/lessons/$lessonId"
          params={{ lessonId: step.lesson_id }}
          {...(step.cell_id === null ? {} : { hash: `cell-${step.cell_id}` })}
          className="button"
          onClick={stepControl}
        >
          {t('home.button.resume')}
        </Link>
        <Minutes line={step.minutes_line} />
      </>
    );
  }
  return (
    <>
      <p>{t('home.step.none')}</p>
      {step.import_link ? (
        <>
          <p className="muted">{t('home.step.none.owner')}</p>
          <Link to="/import" className="button">
            {t('home.button.import')}
          </Link>
        </>
      ) : null}
    </>
  );
}

export function SessionHome() {
  const t = useT('session', en);
  const course = useCourse();
  const client = useQueryClient();
  const navigate = useNavigate();
  const hash = useRouterState({ select: (s) => s.location.hash });
  const { courseId, pointer, lessons: list } = course;
  // `/#course-<id>` moves to the lesson list's group by a history replace (WEB-UI FR-UI-3, session revision).
  useEffect(() => {
    if (hash.startsWith('course-')) void navigate({ to: '/lessons', hash, replace: true });
  }, [hash, navigate]);
  // FR-UI-13: the owner's first-run decision comes before the step renders.
  const deciding = useFirstRun(course.ready ? list : undefined);
  // The home's own lesson session (FR-SESSION-6): the reveal of a recall card opens it; leaving the home ends it.
  const sessions = useMemo(
    () => createLessonSessions({ api: { openSession: statused(sapi.openSession), endSession: statused(sapi.endSession) }, newId: () => crypto.randomUUID() }),
    [],
  );
  useEffect(() => () => void sessions.leave(), [sessions]);
  usePageHideLeave(sessions);
  // The home's served checks (FR-SESSION-6, FR-SESSION-18): shown after the rating, until the session ends.
  const [held, setHeld] = useState<SessionBody | null>(null);
  const [rated, setRated] = useState(false);
  const openLesson: RecallEntryProps['openLesson'] = async (lessonId) => {
    const body = await sessions.open(lessonId);
    if (body === null) throw new Error('session_open_refused');
    setHeld(body);
    return { session_id: body.session_id };
  };
  const onSessionEnded = useCallback(() => {
    setHeld(null);
    setRated(false);
  }, []);
  const onRated = () => {
    setRated(true);
    void client.invalidateQueries({ queryKey: ['session'] });
  };

  const plan = useQuery({ queryKey: ['session', 'plan', courseId], queryFn: () => sapi.getHabitPlan(courseId!), enabled: courseId !== null });
  const routes = useQuery({ queryKey: ['session', 'routes', courseId], queryFn: () => sapi.getRoutes(courseId!), enabled: courseId !== null });

  // The resume target needs its revision's cells before the control is enabled: the pointer's lesson when the pointer
  // holds, and the fallback lesson.
  const pointerLesson = pointer && pointer.course_id === courseId ? list.find((l) => l.lesson_id === pointer.lesson_id && l.latest_sha256) : undefined;
  const fallbackLesson = courseId === null ? null : pickLesson(list, courseId);
  const pointerRevision = useQuery({
    queryKey: ['session', 'revision', pointerLesson?.lesson_id, pointerLesson?.latest_sha256],
    queryFn: () => sapi.getRevision(pointerLesson!.lesson_id, pointerLesson!.latest_sha256!),
    enabled: pointerLesson !== undefined,
  });
  const fallbackRevision = useQuery({
    queryKey: ['session', 'revision', fallbackLesson?.lesson_id, fallbackLesson?.latest_sha256],
    queryFn: () => sapi.getRevision(fallbackLesson!.lesson_id, fallbackLesson!.latest_sha256!),
    enabled: fallbackLesson !== null,
  });

  const ready =
    course.ready &&
    (courseId === null || (plan.isSuccess && routes.isSuccess)) &&
    (pointerLesson === undefined || pointerRevision.isSuccess) &&
    (fallbackLesson === null || fallbackRevision.isSuccess);

  if (deciding) return null;
  if (!ready) {
    return (
      <section aria-label={t('home.region')} className="home-step">
        <p role="status" className="muted">
          {t('home.loading')}
        </p>
      </section>
    );
  }

  const revisionCells: Record<string, readonly Cell[]> = {};
  if (pointerLesson && pointerRevision.data) revisionCells[pointerLesson.latest_sha256!] = cellsOf(pointerRevision.data);
  if (fallbackLesson && fallbackRevision.data) revisionCells[fallbackLesson.latest_sha256!] = cellsOf(fallbackRevision.data);

  const step = nextStep({
    plan: courseId === null ? NO_PLAN : plan.data!,
    routes: routes.data?.routes ?? [],
    lessons: list,
    pointer,
    revision_cells: revisionCells,
    role: course.role,
  });

  const stepLesson = step.kind === 'recall' ? step.card.lesson_id : step.kind === 'resume' ? step.lesson_id : null;
  return (
    <FocusMode focused={readFocus()}>
      <EndOtherLesson lessonId={stepLesson} sessions={sessions} onEnded={onSessionEnded} />
      {rated && held !== null ? <ServedChecks key={held.session_id} checks={checksOf(held)} session_id={held.session_id} postEvent={poster.post} revision={sapi.getRevision} /> : null}
      <section aria-label={t('home.region')} className="home-step">
        <h1>{t('home.region')}</h1>
        <StepView step={step} courseId={courseId} openLesson={openLesson} onRated={onRated} />
      </section>
      <nav data-secondary-row aria-label={t('home.secondary')} className="home-secondary">
        <Link to="/recall">{t('home.link.recall')}</Link>
        <Link to="/progress">{t('home.link.progress')}</Link>
        <Link to="/habit">{t('home.link.habit')}</Link>
        <Link to="/lessons">{t('home.link.lessons')}</Link>
      </nav>
    </FocusMode>
  );
}

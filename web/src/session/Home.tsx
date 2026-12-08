// WEB-SESSION FR-SESSION-4 and FR-SESSION-5: the home at `/` shows exactly one next step, its one primary control and the
// minutes; the habit, progress, recall and lesson links form a secondary row that is not a step.
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useEffect, useMemo } from 'react';
import { useServices } from '../app/context';
import { queries } from '../app/queries';
import { useT } from '../ui/i18n';
import * as sapi from './api';
import type { CardRow, HabitPlan, LessonRow } from './api';
import { cellsOf, faceOf, type Cell } from './cells';
import en from './messages.en';
import { courseOf, nextStep, type MinutesLine, type Step } from './next-step';
import { poster } from './post';
import { RecallEntry, type RecallEntryProps } from './entry';
import { pickLesson, readPointer } from './resume';
import { createLessonSessions, statused } from './session';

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

function StepView({ step, openLesson, onRated }: { step: Step; openLesson: RecallEntryProps['openLesson']; onRated: () => void }) {
  const t = useT('session', en);
  if (step.kind === 'recall') {
    return <RecallStep card={step.card} courseId={step.course_id ?? ''} minutes={step.minutes_line} openLesson={openLesson} onRated={onRated} />;
  }
  if (step.kind === 'review') {
    return (
      <>
        <p>{t('home.step.review', { title: step.route.concepts.join(', ') })}</p>
        <a href={`/review/${step.route_id}`} className="button">
          {t('home.button.review')}
        </a>
        <Minutes line={step.minutes_line} />
      </>
    );
  }
  if (step.kind === 'resume') {
    return (
      <>
        <p>{t('home.step.resume')}</p>
        <Link
          to="/lessons/$lessonId"
          params={{ lessonId: step.lesson_id }}
          {...(step.cell_id === null ? {} : { hash: `cell-${step.cell_id}` })}
          className="button"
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
  const { api } = useServices();
  const me = useQuery(queries(api).me());
  const client = useQueryClient();
  // The home's own lesson session (FR-SESSION-6): the reveal of a recall card opens it; leaving the home ends it.
  const sessions = useMemo(
    () => createLessonSessions({ api: { openSession: statused(sapi.openSession), endSession: statused(sapi.endSession) }, newId: () => crypto.randomUUID() }),
    [],
  );
  useEffect(() => () => void sessions.leave(), [sessions]);
  const openLesson: RecallEntryProps['openLesson'] = async (lessonId) => {
    const body = await sessions.open(lessonId);
    if (body === null) throw new Error('session_open_refused');
    return { session_id: body.session_id };
  };
  const onRated = () => void client.invalidateQueries({ queryKey: ['session'] });
  const lessons = useQuery({ queryKey: ['session', 'lessons'], queryFn: sapi.getLessons, enabled: me.isSuccess });
  const owner = me.data?.id ?? null;
  const pointer = owner === null ? null : readPointer(owner);
  const list: LessonRow[] = lessons.data?.lessons ?? [];
  const course = lessons.isSuccess ? courseOf(list, pointer) : null;

  const plan = useQuery({ queryKey: ['session', 'plan', course], queryFn: () => sapi.getHabitPlan(course!), enabled: course !== null });
  const routes = useQuery({ queryKey: ['session', 'routes', course], queryFn: () => sapi.getRoutes(course!), enabled: course !== null });

  // The resume target needs its revision's cells before the control is enabled: the pointer's lesson when the pointer
  // holds, and the fallback lesson.
  const pointerLesson = pointer && pointer.course_id === course ? list.find((l) => l.lesson_id === pointer.lesson_id && l.latest_sha256) : undefined;
  const fallbackLesson = course === null ? null : pickLesson(list, course);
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
    lessons.isSuccess &&
    (course === null || (plan.isSuccess && routes.isSuccess)) &&
    (pointerLesson === undefined || pointerRevision.isSuccess) &&
    (fallbackLesson === null || fallbackRevision.isSuccess);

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
    plan: course === null ? NO_PLAN : plan.data!,
    routes: routes.data?.routes ?? [],
    lessons: list,
    pointer,
    revision_cells: revisionCells,
    role: me.data?.role,
  });

  return (
    <>
      <section aria-label={t('home.region')} className="home-step">
        <h1>{t('home.region')}</h1>
        <StepView step={step} openLesson={openLesson} onRated={onRated} />
      </section>
      <nav data-secondary-row aria-label={t('home.secondary')} className="home-secondary">
        <a href="/recall">{t('home.link.recall')}</a>
        <a href="/progress">{t('home.link.progress')}</a>
        <a href="/habit">{t('home.link.habit')}</a>
        <Link to="/lessons">{t('home.link.lessons')}</Link>
      </nav>
    </>
  );
}

// WEB-SESSION FR-SESSION-4 and FR-SESSION-5: the home at `/` shows exactly one next step, its one primary control and the
// minutes; the habit, progress, recall and lesson links form a secondary row that is not a step.
import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useServices } from '../app/context';
import { queries } from '../app/queries';
import { useT } from '../ui/i18n';
import * as sapi from './api';
import type { HabitPlan, LessonRow } from './api';
import { cellsOf, type Cell } from './cells';
import en from './messages.en';
import { courseOf, nextStep, type MinutesLine, type Step } from './next-step';
import { pickLesson, readPointer } from './resume';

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

function StepView({ step }: { step: Step }) {
  const t = useT('session', en);
  if (step.kind === 'recall') {
    // The inline recall entry arrives with WEB-SESSION FR-SESSION-6; until then the deck is one click away.
    return (
      <>
        <p>{t('home.step.recall')}</p>
        <a href="/recall" className="button">
          {t('home.button.recall')}
        </a>
        <Minutes line={step.minutes_line} />
      </>
    );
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
        <StepView step={step} />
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

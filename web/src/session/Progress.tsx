// WEB-SESSION FR-SESSION-13: the progress page at `/progress`, for the course the home studies: (a) the habit tracker, (b)
// the habit metrics, (c) the long run (lessons published, cards rated, cards mature), (d) the statements with their
// disputes (FR-SESSION-9). Each section has its own empty state.
import { useQuery } from '@tanstack/react-query';
import { useT } from '../ui/i18n';
import * as sapi from './api';
import type { CardRow } from './api';
import { useCourse } from './course';
import { DisputeDialog, type Statement } from './Disputes';
import { reviewApi } from './Review';
import en from './messages.en';
import { pickLesson } from './resume';

export const MATURE_DAYS = 21;

export interface TrackerDay {
  day: string;
  studied: boolean;
}

/** The habit tracker as a calendar of days: each day marked in text as well as colour. */
export function Tracker({ days }: { days: readonly TrackerDay[] }) {
  const t = useT('session', en);
  return (
    <table className="habit-tracker">
      <caption>{t('progress.tracker')}</caption>
      <tbody>
        {days.map((d) => (
          <tr key={d.day} className={d.studied ? 'studied' : 'missed'}>
            <th scope="row">{d.day}</th>
            <td>{d.studied ? t('progress.studied') : t('progress.missed')}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** A metric as text: a percentage, or "not yet" when the metric has no value (null). */
export const metricText = (value: number | null, notYet = 'not yet'): string => (value === null ? notYet : `${Math.round(value * 100)}%`);

const DAY_MS = 86_400_000;
const dayIndex = (day: string): number => Date.parse(`${day}T00:00:00Z`) / DAY_MS;

/** The cards whose due day is at least `mature_days` after `day`; "at least" when the server's list is capped. */
export const matureCount = (input: { day: string; cards: readonly Pick<CardRow, 'due'>[]; rated_count: number; mature_days: number }): {
  count: number;
  atLeast: boolean;
} => ({
  count: input.cards.filter((c) => dayIndex(c.due) - dayIndex(input.day) >= input.mature_days).length,
  atLeast: input.rated_count > input.cards.length,
});

interface TrackerBody {
  days: TrackerDay[];
}
interface MetricsBody {
  days_studied: number;
  misses: number;
  double_misses: number;
  longest_run_days: number;
  cue: { sessions: number; on_time: number };
  first_action: { count: number; within_nfr: number; median_ms: number | null };
  recall_accuracy: number | null;
}

export function ProgressPage() {
  const t = useT('session', en);
  const course = useCourse();
  const courseId = course.courseId;
  const tracker = useQuery({ queryKey: ['session', 'tracker', courseId], queryFn: () => sapi.getTracker(courseId!, 28) as Promise<TrackerBody>, enabled: courseId !== null });
  const metrics = useQuery({ queryKey: ['session', 'metrics', courseId], queryFn: () => sapi.getMetrics(courseId!) as Promise<MetricsBody>, enabled: courseId !== null });
  const cards = useQuery({ queryKey: ['session', 'cards', courseId], queryFn: () => sapi.getCards(courseId!), enabled: courseId !== null });
  const statements = useQuery({ queryKey: ['session', 'diagnoses', courseId], queryFn: () => sapi.getDiagnoses(courseId!), enabled: courseId !== null });

  if (!course.ready) return <p role="status">{t('home.loading')}</p>;
  if (courseId === null) return <p>{t('progress.no_course')}</p>;

  const published = course.lessons.filter((l) => l.course_id === courseId && l.latest_sha256 !== null).length;
  const mature = cards.data ? matureCount({ day: cards.data.day, cards: cards.data.cards, rated_count: cards.data.rated_count, mature_days: MATURE_DAYS }) : null;
  const first = pickLesson(course.lessons, courseId);
  const list = (statements.data?.diagnoses ?? []) as Statement[];
  const m = metrics.data;

  return (
    <div className="progress">
      <h1>{t('progress.title')}</h1>
      <section aria-labelledby="progress-tracker">
        <h2 id="progress-tracker">{t('progress.tracker')}</h2>
        {tracker.data && tracker.data.days.length > 0 ? <Tracker days={tracker.data.days} /> : <p>{t('progress.tracker_empty')}</p>}
      </section>
      <section aria-labelledby="progress-metrics">
        <h2 id="progress-metrics">{t('progress.metrics')}</h2>
        {m ? (
          <dl>
            <dt>{t('progress.days_studied')}</dt>
            <dd>{m.days_studied}</dd>
            <dt>{t('progress.misses')}</dt>
            <dd>{m.misses}</dd>
            <dt>{t('progress.on_time')}</dt>
            <dd>{metricText(m.cue.sessions === 0 ? null : m.cue.on_time / m.cue.sessions)}</dd>
            <dt>{t('progress.recall_accuracy')}</dt>
            <dd>{metricText(m.recall_accuracy)}</dd>
          </dl>
        ) : (
          <p>{t('progress.metrics_empty')}</p>
        )}
      </section>
      <section aria-labelledby="progress-long-run">
        <h2 id="progress-long-run">{t('progress.long_run')}</h2>
        <p>{t('progress.lessons_published', { count: published })}</p>
        {cards.data ? <p>{t('progress.cards_rated', { count: cards.data.rated_count })}</p> : null}
        {mature ? <p>{t(mature.atLeast ? 'progress.cards_mature_least' : 'progress.cards_mature', { count: mature.count })}</p> : null}
      </section>
      <section aria-labelledby="progress-statements">
        <h2 id="progress-statements">{t('progress.statements')}</h2>
        {list.length === 0 ? <p>{t('progress.statements_empty')}</p> : null}
        {list.map((s) => (
          <DisputeDialog key={s.statement_id} statement={s} api={reviewApi} firstLesson={first?.lesson_id} onClose={() => undefined} />
        ))}
      </section>
    </div>
  );
}

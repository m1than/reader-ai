// WEB-SESSION FR-SESSION-13: the progress page at `/progress`, for the course the home studies: (a) the habit tracker, (b)
// the habit metrics, (c) the long run (lessons published, cards rated, cards mature), (d) the statements with their
// disputes (FR-SESSION-9). Each section has its own empty state.
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useLocale, useT } from '../ui/i18n';
import * as sapi from './api';
import type { CardRow } from './api';
import { useCourse } from './course';
import { DisputeDialog, disputeApi, type Statement } from './Disputes';
import en from './messages.en';
import { conceptLabel } from './labels';

export const MATURE_DAYS = 21;
/** The tracker's day choices (FR-SESSION-13 (a)); 28 is the default. */
export const DAY_CHOICES = [28, 91, 366] as const;
type DayChoice = (typeof DAY_CHOICES)[number];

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

/** One row of GET /api/learner/diagnoses (SRV-LEARNER FR-LEARNER-16). */
interface DiagnosisRow {
  id: string;
  text: string;
  concept: string;
  disputed: boolean;
  created_at?: string | undefined;
}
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
  const { formatLocale } = useLocale();
  const course = useCourse();
  const courseId = course.courseId;
  const [days, setDays] = useState<DayChoice>(28);
  const [disputedIds, setDisputedIds] = useState<readonly string[]>([]);
  const tracker = useQuery({ queryKey: ['session', 'tracker', courseId, days], queryFn: () => sapi.getTracker(courseId!, days) as Promise<TrackerBody>, enabled: courseId !== null });
  const metrics = useQuery({ queryKey: ['session', 'metrics', courseId], queryFn: () => sapi.getMetrics(courseId!) as Promise<MetricsBody>, enabled: courseId !== null });
  const cards = useQuery({ queryKey: ['session', 'cards', courseId], queryFn: () => sapi.getCards(courseId!), enabled: courseId !== null });
  const statements = useQuery({ queryKey: ['session', 'diagnoses', courseId], queryFn: () => sapi.getDiagnoses(courseId!), enabled: courseId !== null });
  const state = useQuery({ queryKey: ['session', 'state', courseId], queryFn: () => sapi.getState(courseId!), enabled: courseId !== null });

  if (!course.ready) return <p role="status">{t('home.loading')}</p>;
  if (courseId === null) return <p>{t('progress.no_course')}</p>;

  const published = course.lessons.filter((l) => l.course_id === courseId && l.latest_sha256 !== null);
  // A dispute opens a session on the course's first published lesson (FR-SESSION-9), not the next one to study.
  const firstPublished = [...published].sort((a, b) => a.ordinal - b.ordinal)[0]?.lesson_id;
  const mature = cards.data ? matureCount({ day: cards.data.day, cards: cards.data.cards, rated_count: cards.data.rated_count, mature_days: MATURE_DAYS }) : null;
  // SRV-LEARNER's diagnoses rows name the statement `id`; the dispute event's `statement_id` is that id. Newest first; a
  // statement with no date keeps its place at the end.
  const list = ((statements.data?.diagnoses ?? []) as DiagnosisRow[])
    .map((d): Statement => ({ statement_id: d.id, text: d.text, concept: d.concept, disputed: d.disputed, created_at: d.created_at }))
    .sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? ''));
  const dateText = (iso: string | undefined): string | null =>
    iso === undefined || Number.isNaN(Date.parse(iso)) ? null : new Date(iso).toLocaleDateString(formatLocale, { dateStyle: 'medium' });
  const m = metrics.data;

  return (
    <div className="progress">
      <h1>{t('progress.title')}</h1>
      <section aria-labelledby="progress-tracker">
        <h2 id="progress-tracker">{t('progress.tracker')}</h2>
        <label>
          {t('progress.days_choice')}{' '}
          <select value={days} onChange={(e) => setDays(Number(e.target.value) as DayChoice)}>
            {DAY_CHOICES.map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        </label>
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
            <dt>{t('progress.double_misses')}</dt>
            <dd>{m.double_misses}</dd>
            <dt>{t('progress.longest_run')}</dt>
            <dd>{m.longest_run_days}</dd>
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
        <p>{t('progress.lessons_published', { count: published.length })}</p>
        {cards.data ? <p>{t('progress.cards_rated', { count: cards.data.rated_count })}</p> : null}
        {mature ? <p>{t(mature.atLeast ? 'progress.cards_mature_least' : 'progress.cards_mature', { count: mature.count })}</p> : null}
      </section>
      <section aria-labelledby="progress-statements">
        <h2 id="progress-statements">{t('progress.statements')}</h2>
        {list.length === 0 ? <p>{t('progress.statements_empty')}</p> : null}
        {list.map((s) => (
          <div key={s.statement_id}>
            <p>
              <span className="muted">{t('progress.concept', { concept: conceptLabel(state.data, s.concept) })}</span>
              {dateText(s.created_at) ? <time dateTime={s.created_at}> {dateText(s.created_at)}</time> : null}
            </p>
            <DisputeDialog
              statement={{ ...s, disputed: s.disputed || disputedIds.includes(s.statement_id) }}
              api={disputeApi}
              firstLesson={firstPublished}
              onClose={() => undefined}
              onDisputed={(done) => setDisputedIds((ids) => [...ids, done.statement_id])}
            />
          </div>
        ))}
      </section>
    </div>
  );
}

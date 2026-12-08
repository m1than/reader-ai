// WEB-SESSION FR-SESSION-12: habit setup at `/habit`. The implementation intention (cue time, place, stack, obstacle,
// if-then) is a full replace: every optional field posts null when empty. The client applies SRV-HABIT's text rules
// (habit-text.ts) before it sends; a refusal shows its catalogue text, course_unknown the course's empty state.
import { useEffect, useState, type FormEvent } from 'react';
import { useT } from '../ui/i18n';
import * as sapi from './api';
import { useCourse } from './course';
import { checkedHabitText, isCueTime, isEmptyHabitText, trimPy } from './habit-text';
import { errorKey } from './codes';
import en from './messages.en';

/** The habit page at `/habit`, for the course the home studies. */
export function HabitPage() {
  const t = useT('session', en);
  const course = useCourse();
  if (!course.ready) return <p role="status">{t('home.loading')}</p>;
  if (course.courseId === null) return <p>{t('progress.no_course')}</p>;
  return <HabitSetup courseId={course.courseId} api={{ getIntention: sapi.getIntention as IntentionApi['getIntention'], putIntention: sapi.putIntention }} />;
}

export interface IntentionApi {
  getIntention: (courseId: string) => Promise<{ intention: Record<string, string | null> | null; prefill?: { obstacle?: string | null; if_then?: string | null } }>;
  putIntention: (body: Record<string, unknown>) => Promise<unknown>;
}

interface Fields {
  cue_time: string;
  place: string;
  stack: string;
  obstacle: string;
  if_then: string;
}

const EMPTY: Fields = { cue_time: '', place: '', stack: '', obstacle: '', if_then: '' };

export function HabitSetup({ courseId, api }: { courseId: string; api: IntentionApi }) {
  const t = useT('session', en);
  const [fields, setFields] = useState<Fields>(EMPTY);
  const [loaded, setLoaded] = useState(false);
  // What the last Save refused: the place or the cue time, or an optional field that is too long or holds a refused character.
  const [missing, setMissing] = useState<false | 'required' | 'optional'>(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api
      .getIntention(courseId)
      .then((body) => {
        if (!alive) return;
        const stored = body.intention;
        setFields(
          stored
            ? {
                cue_time: stored.cue_time ?? '',
                place: stored.place ?? '',
                stack: stored.stack ?? '',
                obstacle: stored.obstacle ?? '',
                if_then: stored.if_then ?? '',
              }
            : { ...EMPTY, obstacle: body.prefill?.obstacle ?? '', if_then: body.prefill?.if_then ?? '' },
        );
        setLoaded(true);
      })
      .catch((e: unknown) => {
        if (!alive) return;
        const code = (e as { code?: string }).code;
        setError(code === 'course_unknown' ? t(errorKey('course_unknown')) : t(errorKey(code ?? 'generic')));
      });
    return () => {
      alive = false;
    };
  }, [api, courseId, t]);

  const set = (key: keyof Fields) => (e: { target: { value: string } }) => setFields((f) => ({ ...f, [key]: e.target.value }));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setMessage('');
    setMissing(false);
    const place = checkedHabitText(fields.place, 120, 'place');
    if (place === null) {
      setMissing('required');
      return;
    }
    // An optional field is null when empty after the server's trim, its cleaned text when valid, and refused (not sent)
    // when too long or holding a refused character: the route is a full replace, so a refused field is never sent as null.
    const optional = (value: string, max: number): string | null | undefined => {
      if (isEmptyHabitText(value)) return null;
      return checkedHabitText(value, max, 'optional') ?? undefined;
    };
    const cue = trimPy(fields.cue_time);
    const stack = optional(fields.stack, 120);
    const obstacle = optional(fields.obstacle, 500);
    const ifThen = optional(fields.if_then, 500);
    if (cue !== '' && !isCueTime(cue)) {
      setMissing('required');
      return;
    }
    if (stack === undefined || obstacle === undefined || ifThen === undefined) {
      setMissing('optional');
      return;
    }
    try {
      await api.putIntention({
        course_id: courseId,
        cue_time: cue === '' ? null : cue,
        place,
        stack,
        obstacle,
        if_then: ifThen,
      });
      setMessage(t('habit.saved'));
    } catch (e) {
      const code = (e as { code?: string }).code;
      setError(t(errorKey(code ?? 'generic')));
    }
  };

  if (error !== null) return <p role="status">{error}</p>;
  return (
    <section aria-labelledby="habit-title">
      <h1 id="habit-title">{t('habit.title')}</h1>
      {loaded ? (
        <form onSubmit={(e) => void submit(e)}>
          <label>
            {t('habit.cue_time')}
            <input type="time" value={fields.cue_time} onChange={set('cue_time')} />
          </label>
          <label>
            {t('habit.place')}
            <input type="text" value={fields.place} onChange={set('place')} />
          </label>
          <label>
            {t('habit.stack')}
            <input type="text" value={fields.stack} onChange={set('stack')} />
          </label>
          <label>
            {t('habit.obstacle')}
            <input type="text" value={fields.obstacle} onChange={set('obstacle')} />
          </label>
          <label>
            {t('habit.if_then')}
            <input type="text" value={fields.if_then} onChange={set('if_then')} />
          </label>
          {missing === false ? null : <p role="alert">{t(missing === 'optional' ? 'habit.check_optional' : 'habit.check')}</p>}
          <button type="submit">{t('habit.save')}</button>
        </form>
      ) : null}
      {message ? <p role="status">{message}</p> : null}
    </section>
  );
}

// Q6's lesson choice (SRV-GOAL FR-GOAL-26 e), also the editor's lesson boxes on the goal page (FR-GOAL-28): per lesson
// a "Focus" and a "Not needed" box, exclusive within a row, at most `focus_lessons_max` focus boxes.
import { useId } from 'react';
import { textLang } from '../ui/i18n';
import { useGoalT } from './hooks';

export const FOCUS_MAX = 5;

export interface PickLesson {
  id: string;
  title: string;
}

export function LessonPicks({
  lessons,
  focus,
  skip,
  onChange,
  legend,
}: {
  lessons: readonly PickLesson[];
  focus: readonly string[];
  skip: readonly string[];
  onChange: (focus: string[], skip: string[]) => void;
  legend: string;
}) {
  const t = useGoalT();
  const id = useId();
  const full = focus.length >= FOCUS_MAX;
  // Lists stay in lesson order (FR-GOAL-26 e).
  const ordered = (set: Set<string>) => lessons.map((l) => l.id).filter((x) => set.has(x));
  const toggle = (lessonId: string, which: 'focus' | 'skip', on: boolean) => {
    const f = new Set(focus);
    const s = new Set(skip);
    if (which === 'focus') {
      if (on) {
        f.add(lessonId);
        s.delete(lessonId);
      } else f.delete(lessonId);
    } else if (on) {
      s.add(lessonId);
      f.delete(lessonId);
    } else s.delete(lessonId);
    onChange(ordered(f), ordered(s));
  };
  return (
    <fieldset className="goal-picks">
      <legend tabIndex={-1} data-goal-focus="">
        {legend}
      </legend>
      {full ? (
        <p className="goal-hint" id={`${id}-limit`}>
          {t('panel.focus_limit')}
        </p>
      ) : null}
      <ol className="goal-pick-list">
        {lessons.map((l, i) => {
          const name = t('panel.lesson_number', { n: String(i + 1), title: l.title });
          const isFocus = focus.includes(l.id);
          return (
            <li key={l.id} className="goal-pick-row">
              <span className="goal-pick-title" lang={textLang(l.title)}>
                {name}
              </span>
              <label className="goal-check">
                <input
                  type="checkbox"
                  checked={isFocus}
                  disabled={full && !isFocus}
                  aria-describedby={full && !isFocus ? `${id}-limit` : undefined}
                  aria-label={`${t('panel.focus')}: ${name}`}
                  onChange={(e) => toggle(l.id, 'focus', e.target.checked)}
                />
                <span aria-hidden="true">{t('panel.focus')}</span>
              </label>
              <label className="goal-check">
                <input
                  type="checkbox"
                  checked={skip.includes(l.id)}
                  aria-label={`${t('panel.not_needed')}: ${name}`}
                  onChange={(e) => toggle(l.id, 'skip', e.target.checked)}
                />
                <span aria-hidden="true">{t('panel.not_needed')}</span>
              </label>
            </li>
          );
        })}
      </ol>
    </fieldset>
  );
}

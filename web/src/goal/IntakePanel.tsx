// The intake panel (SRV-GOAL FR-GOAL-26; ADR-0046 D2, Q0-Q8): one intake driven through FR-GOAL-5's view. Nothing is
// requested before the learner's press; every write sends the view's step; the host may add a course id to a started
// panel (no remount), which re-reads the intake once.
import './goal.css';
import { Button } from '@acme/ui/button';
import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { textLang } from '../ui/i18n';
import type { ConsentTexts, GoalApi, Language, StartBody, StartView, View } from './api';
import { GoalEditor } from './GoalEditor';
import { codeOf, message, useGoalT, useInvalidateCourse } from './hooks';
import { LessonPicks } from './LessonPicks';

export const PENDING_POLL_MS = 1000;
export const ANSWER_CHARS = 500;
const REDO_TEXT = ['Q1', 'Q2', 'Q3', 'Q4'] as const;

export interface GoalKey {
  material_id?: string;
  course_title?: string;
  course_id?: string;
}

const points = (s: string) => [...s].length;
const goalHref = (courseId: string) => `/courses/${encodeURIComponent(courseId)}/goal`;

export function IntakePanel({
  api,
  goalKey,
  language,
  resumable = false,
  attachProblem = null,
  problemCourse,
  onRetryAttach,
  onStarted,
  initial,
}: {
  /** Stories only: a panel already started on this start view. */
  initial?: StartView | undefined;
  api: GoalApi;
  goalKey: GoalKey;
  language: Language;
  resumable?: boolean;
  attachProblem?: 'network' | 'draft_exists' | null;
  /** The course an attach failure concerns, when the panel is not keyed by it (WEB-PLAN FR-IMPORT-6). */
  problemCourse?: string | undefined;
  onRetryAttach?: (() => void) | undefined;
  onStarted?: (() => void) | undefined;
}) {
  const t = useGoalT();
  const id = useId();
  const invalidate = useInvalidateCourse();
  const [view, setView] = useState<View | null>(() => {
    if (!initial) return null;
    const { frame: _f, consent_texts: _c, ...rest } = initial;
    return rest;
  });
  const [frame, setFrame] = useState<string | null>(initial?.frame ?? null);
  const [texts, setTexts] = useState<ConsentTexts | null>(initial?.consent_texts ?? null);
  const [notice, setNotice] = useState<string | null>(null);
  const [retry, setRetry] = useState<(() => void) | null>(null);
  const [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState('');
  const [answerError, setAnswerError] = useState(false);
  const [chip, setChip] = useState('');
  const [picks, setPicks] = useState<{ focus: string[]; skip: string[] }>({ focus: [], skip: [] });
  const [redoSlot, setRedoSlot] = useState('Q1');
  const root = useRef<HTMLElement>(null);
  const courseId = goalKey.course_id;
  // The shown step's identity: the server also bumps `step` on a consent toggle and on attach (FR-GOAL-5), which must
  // keep a half-typed answer, the chip, focus and unsaved Q8 edits.
  const stepKey = view ? `${view.intake_id}:${view.phase}:${view.slot}:${view.probe}` : '';

  const show = (next: View) => {
    setView(next);
    setNotice(null);
    setRetry(null);
  };
  const read = async (intakeId: string) => show(await api.intake(intakeId));

  // Every failure: the catalogue's line; some codes re-read or reset (FR-GOAL-26 "Answers").
  const fail = (e: unknown, again: () => void) => {
    const code = codeOf(e);
    if (code === 'step_stale' || code === 'pending' || code === 'intake_closed') {
      if (view) void read(view.intake_id).catch(() => undefined).then(() => setNotice(code === 'intake_closed' ? null : message(code, t)));
      return;
    }
    if (code === 'intake_unknown') {
      setView(null);
      setNotice(message(code, t));
      setRetry(null);
      return;
    }
    setNotice(message(code, t));
    setRetry(['course_unknown', 'not_attached', 'redo_limit', 'no_course'].includes(code) ? null : () => again);
  };

  const run = async (action: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    try {
      await action();
    } catch (e) {
      fail(e, () => void run(action));
    } finally {
      setBusy(false);
    }
  };

  const begin = () =>
    run(async () => {
      let body: StartBody;
      if (courseId) {
        // A failed course-list read stops here (with Retry): starting anyway could orphan a material draft.
        const material = goalKey.material_id ?? (await api.courseMaterial(courseId));
        if (material) {
          try {
            await api.attach(material, courseId);
          } catch (e) {
            if (codeOf(e) !== 'draft_exists') throw e;
          }
        }
        body = { course_id: courseId, language, consent_intake: false };
      } else {
        body = { material_id: goalKey.material_id ?? '', course_title: goalKey.course_title ?? '', language, consent_intake: false };
      }
      const started = await api.start(body);
      // eslint-disable-next-line @typescript-eslint/no-unused-vars
      const { frame: f, consent_texts: c, ...rest } = started;
      setFrame(f);
      setTexts(c);
      show(rest);
      onStarted?.();
    });

  // The host added the course id to a started panel (WEB-PLAN FR-IMPORT-6): one re-read, no remount.
  const seenCourse = useRef(courseId);
  useEffect(() => {
    if (seenCourse.current === courseId) return;
    seenCourse.current = courseId;
    if (view) void read(view.intake_id).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [courseId]);

  // (b) A pending intake is re-read every PENDING_POLL_MS until its phase changes (or the panel unmounts).
  const pendingOf = view && (view.phase === 'pending' || view.phase === 'summary_pending') ? `${view.intake_id}|${view.phase}` : null;
  useEffect(() => {
    if (!pendingOf || !view) return undefined;
    const intakeId = view.intake_id;
    const timer = window.setInterval(() => {
      void api
        .intake(intakeId)
        .then(show)
        .catch((e: unknown) => {
          // A failed poll shows its line without a Retry: the next tick reads again.
          fail(e, () => undefined);
          setRetry(null);
        });
    }, PENDING_POLL_MS);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingOf]);

  // A new step resets the step's inputs and takes focus (never lost to body); a panel reset after intake_unknown
  // focuses its start button.
  const hadView = useRef(view !== null);
  useEffect(() => {
    if (!view) {
      if (hadView.current) root.current?.querySelector<HTMLElement>('[data-goal-start]')?.focus();
      hadView.current = false;
      return;
    }
    hadView.current = true;
    setAnswer('');
    setAnswerError(false);
    setChip('');
    setPicks({ focus: view.fields?.focus_lessons ?? [], skip: view.fields?.skip_lessons ?? [] });
    root.current?.querySelector<HTMLElement>('[data-goal-focus]')?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stepKey]);

  const chipKey = view ? Object.keys(view.chips)[0] : undefined;
  const withChip = (body: Record<string, unknown>) => (chipKey && chip !== '' && view?.probe === 0 ? { ...body, [chipKey]: chip } : body);
  const step = (body: Record<string, unknown>) => {
    if (!view) return Promise.resolve();
    const at = view;
    return run(async () => show(await api.step(at.intake_id, { step: at.step, ...body })));
  };
  const sendAnswer = (e: FormEvent) => {
    e.preventDefault();
    const text = answer.trim();
    if (points(text) < 1 || points(text) > ANSWER_CHARS) {
      setAnswerError(true);
      return;
    }
    void step(withChip({ answer: text }));
  };

  const phase = view?.phase;
  const doneShown = view !== null && phase !== 'summary_pending' && phase !== 'summary' && phase !== 'closed';
  const redoSlots = [...REDO_TEXT, ...(courseId ? ['Q6'] : []), 'Q7'];

  const renderStep = () => {
    if (!view) return null;
    if (view.phase === 'pending' || view.phase === 'summary_pending')
      return (
        <p role="status" tabIndex={-1} data-goal-focus="" className="goal-status">
          {view.phase === 'pending' ? t('panel.pending') : t('panel.summary_pending')}
        </p>
      );
    if (view.phase === 'form')
      return (
        <div className="goal-step">
          <p tabIndex={-1} data-goal-focus="">
            {t('panel.form')}
          </p>
          <p className="goal-hint">{goalKey.material_id ? t('panel.form_import') : t('panel.form_course')}</p>
          <div className="state-actions">
            <Button onClick={() => void step({ form: true })} disabled={busy}>
              {t('panel.continue_step')}
            </Button>
          </div>
        </div>
      );
    if (view.phase === 'wait_course')
      return (
        <p tabIndex={-1} data-goal-focus="" className="goal-step">
          {t('panel.wait_course')}
        </p>
      );
    if (view.phase === 'ask' && view.kind === 'pick')
      return (
        <div className="goal-step">
          <LessonPicks
            lessons={(view.lessons ?? []).map((l) => ({ id: l.id, title: l.title }))}
            focus={picks.focus}
            skip={picks.skip}
            legend={view.text ?? ''}
            onChange={(focus, skip) => setPicks({ focus, skip })}
          />
          <div className="state-actions">
            <Button onClick={() => void step({ focus_lessons: picks.focus, skip_lessons: picks.skip })} disabled={busy}>
              {t('panel.save_choice')}
            </Button>
            {view.skippable ? (
              <Button variant="outline" color="neutral" onClick={() => void step({ skip: true })} disabled={busy}>
                {t('panel.skip')}
              </Button>
            ) : null}
          </div>
        </div>
      );
    if (view.phase === 'ask') {
      const errId = `${id}-answer-error`;
      const chipName = chipKey === 'goal_kind' ? t('panel.chips.goal_kind') : t('panel.chips.self_level');
      const values = chipKey ? view.chips[chipKey] ?? [] : [];
      return (
        <form className="goal-step" noValidate onSubmit={sendAnswer}>
          {view.probe > 0 ? <p className="goal-probe-mark">{view.by === 'model' ? t('panel.followup_model') : t('panel.followup')}</p> : null}
          <label htmlFor={`${id}-answer`} className="goal-question" lang={view.text ? textLang(view.text) : undefined}>
            {view.text}
          </label>
          <textarea
            id={`${id}-answer`}
            data-goal-focus=""
            rows={3}
            value={answer}
            aria-invalid={answerError ? 'true' : undefined}
            aria-describedby={answerError ? errId : undefined}
            onChange={(e) => {
              setAnswer(e.target.value);
              setAnswerError(false);
            }}
          />
          {answerError ? (
            <p id={errId} className="goal-error">
              {t('panel.answer_error')}
            </p>
          ) : null}
          {chipKey && view.probe === 0 ? (
            <div role="radiogroup" aria-labelledby={`${id}-chips`} className="goal-chips">
              <p id={`${id}-chips`} className="goal-chips-label">
                {chipName}
              </p>
              {['', ...values].map((value) => (
                <label key={value || 'none'} className="goal-chip">
                  <input type="radio" name={`${id}-chip`} value={value} checked={chip === value} onChange={() => setChip(value)} />
                  {value === '' ? t('panel.chips.none') : t.enum(chipKey, value)}
                </label>
              ))}
            </div>
          ) : null}
          <div className="state-actions">
            <Button type="submit" disabled={busy}>
              {t('panel.answer')}
            </Button>
            {view.skippable ? (
              <Button type="button" variant="outline" color="neutral" onClick={() => void step(withChip({ skip: true }))} disabled={busy}>
                {t('panel.skip')}
              </Button>
            ) : null}
          </div>
        </form>
      );
    }
    if (view.phase === 'summary') {
      const f = view.fields;
      return (
        <div className="goal-step">
          {view.cap ? <p className="goal-hint">{view.cap === 'time' ? t('panel.cap.time') : t('panel.cap.turns')}</p> : null}
          <GoalEditor
            key={view.intake_id}
            mode="q8"
            initial={{
              statement: view.statement_draft ?? '',
              outcome: f?.outcome ?? null,
              why: f?.why ?? null,
              evidence: f?.evidence ?? null,
              experience: f?.experience ?? null,
              obstacle: f?.obstacle ?? null,
              if_then: f?.if_then ?? null,
              use_contexts: f?.use_contexts ?? [],
              goal_kind: f?.goal_kind ?? null,
              self_level: f?.self_level ?? null,
              focus_lessons: [],
              skip_lessons: [],
            }}
            consentTexts={texts ?? undefined}
            submitLabel={t('panel.approve')}
            onSubmit={(body) =>
              run(async () => {
                await api.approve(view.intake_id, body);
                show({ ...view, phase: 'closed' });
                await invalidate(courseId);
              })
            }
          />
          <div className="goal-redo">
            <label htmlFor={`${id}-redo`}>{t('panel.redo_label')}</label>
            <select id={`${id}-redo`} value={redoSlot} onChange={(e) => setRedoSlot(e.target.value)}>
              {redoSlots.map((s) => (
                <option key={s} value={s}>
                  {t.maybe(`slot.${s}`, undefined, s)}
                </option>
              ))}
            </select>
            <Button variant="outline" color="neutral" size="sm" disabled={busy} onClick={() => void run(async () => show(await api.redo(view.intake_id, redoSlot)))}>
              {t('panel.redo')}
            </Button>
          </div>
        </div>
      );
    }
    if (view.phase === 'closed')
      return (
        <div className="goal-step">
          <p tabIndex={-1} data-goal-focus="">
            {t('panel.closed')}
          </p>
          {courseId ? <a href={goalHref(courseId)}>{t('panel.open_goal')}</a> : null}
        </div>
      );
    return null;
  };

  return (
    <section id="goal" ref={root} className="goal-panel" aria-labelledby={`${id}-h`}>
      <h2 id={`${id}-h`}>{t('panel.heading')}</h2>
      {attachProblem === 'network' ? (
        <div className="goal-notice" role="status">
          <p>{t('panel.attach_problem')}</p>
          <Button variant="outline" color="neutral" size="sm" onClick={() => onRetryAttach?.()}>
            {t('panel.retry')}
          </Button>
        </div>
      ) : null}
      {attachProblem === 'draft_exists' && (problemCourse ?? courseId) ? (
        <div className="goal-notice" role="status">
          <p>{t('panel.draft_exists')}</p>
          <a href={goalHref((problemCourse ?? courseId)!)}>{t('panel.open_goal')}</a>
        </div>
      ) : null}
      {view === null ? (
        <div className="goal-step">
          <p className="goal-hint">{t('panel.intro')}</p>
          <div className="state-actions">
            <Button data-goal-start="" onClick={() => void begin()} disabled={busy}>
              {resumable ? t('panel.continue') : t('panel.start')}
            </Button>
          </div>
        </div>
      ) : null}
      {view && frame && phase !== 'closed' ? (
        <p className="goal-frame" lang={textLang(frame)}>
          {frame}
        </p>
      ) : null}
      {view && phase !== 'closed' ? (
        <div className="goal-consent">
          <label className="goal-check">
            <input
              type="checkbox"
              checked={view.consent_intake}
              disabled={busy}
              aria-describedby={texts ? `${id}-consent` : undefined}
              onChange={(e) => {
                const on = e.target.checked;
                void run(async () => show(await api.consent(view.intake_id, on)));
              }}
            />
            {t('panel.consent_intake')}
          </label>
          {texts ? (
            <p id={`${id}-consent`} className="goal-hint" lang={textLang(texts.intake)}>
              {texts.intake}
            </p>
          ) : null}
        </div>
      ) : null}
      {renderStep()}
      {notice ? (
        <div className="goal-notice" role="status">
          <p>{notice}</p>
          {retry ? (
            <Button variant="outline" color="neutral" size="sm" onClick={() => retry()}>
              {t('panel.retry')}
            </Button>
          ) : null}
        </div>
      ) : null}
      {doneShown ? (
        <div className="state-actions goal-done">
          <Button variant="ghost" color="neutral" disabled={busy} onClick={() => void run(async () => show(await api.done(view.intake_id)))}>
            {t('panel.done_for_now')}
          </Button>
        </div>
      ) : null}
    </section>
  );
}

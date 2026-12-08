// The goal page (SRV-GOAL FR-GOAL-27, -29, -30; route /courses/$courseId/goal, WEB-UI FR-UI-35): the current goal, its
// consent switches, edit, withdraw, delete and export, the re-ask card, the course's lessons with their flags and the
// "not needed" offer, the versions; without a goal, the intake panel.
import './goal.css';
import { Button } from '@acme/ui/button';
import { Dialog } from '@acme/ui/dialog';
import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { useServices } from '../app/context';
import { queries } from '../app/queries';
import { textLang, useLocale } from '../ui/i18n';
import { PHRASING_KEYS, type Current, type GoalPageBody } from './api';
import { useGoalPage } from './flags';
import { GoalEditor } from './GoalEditor';
import { codeOf, message, useGoalApi, useGoalT, useInvalidateCourse, useLanguage, type GoalT } from './hooks';
import { IntakePanel } from './IntakePanel';

const PHRASING_TERMS = {
  outcome: 'editor.outcome',
  why: 'editor.why',
  evidence: 'editor.evidence',
  experience: 'editor.experience',
  obstacle: 'editor.obstacle',
  if_then: 'editor.if_then',
} as const;

type Reask = { id: string; trigger: string; statement: string | null; refocus: boolean };

const wholeBody = (c: Current, consent: { tutor: boolean; compile: boolean }) => ({
  statement: c.statement,
  ...Object.fromEntries(PHRASING_KEYS.map((k) => [k, c[k]])),
  use_contexts: c.use_contexts,
  goal_kind: c.goal_kind,
  self_level: c.self_level,
  focus_lessons: c.focus_lessons,
  skip_lessons: c.skip_lessons,
  consent,
});

/** FR-GOAL-29: the export, built in the browser; no request. */
const download = (page: GoalPageBody) => {
  const blob = new Blob([JSON.stringify({ course_id: page.course_id, current: page.current, versions: page.versions }, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `goal-${page.course_id}.json`;
  a.click();
  URL.revokeObjectURL(url);
};

function GoalDialog({
  open,
  title,
  children,
  confirmLabel,
  danger = false,
  disabled = false,
  onConfirm,
  onClose,
  t,
}: {
  open: boolean;
  title: string;
  children: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  disabled?: boolean;
  onConfirm: () => void;
  onClose: () => void;
  t: GoalT;
}) {
  const cancel = useRef<HTMLButtonElement>(null);
  return (
    <Dialog.Root open={open} onOpenChange={(next) => (next ? undefined : onClose())}>
      <Dialog.Portal>
        <Dialog.Backdrop />
        <Dialog.Popup initialFocus={cancel} className="goal-dialog">
          <Dialog.Title>{title}</Dialog.Title>
          <div className="goal-dialog-body">{children}</div>
          <div className="state-actions">
            <Button ref={cancel} variant="outline" color="neutral" onClick={onClose}>
              {t('page.cancel')}
            </Button>
            <Button color={danger ? 'danger' : 'accent'} disabled={disabled} onClick={onConfirm}>
              {confirmLabel}
            </Button>
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function GoalPage({ courseId }: { courseId: string }) {
  const t = useGoalT();
  const id = useId();
  const api = useGoalApi();
  const language = useLanguage();
  const { formatLocale } = useLocale();
  const { api: app } = useServices();
  const invalidate = useInvalidateCourse();
  const page = useGoalPage(courseId);
  const me = useQuery(queries(app).me());
  const lessonList = useQuery(queries(app).lessons());
  const [editing, setEditing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [dialog, setDialog] = useState<null | 'withdraw' | 'delete'>(null);
  const [typed, setTyped] = useState('');
  const [dialogIssue, setDialogIssue] = useState<string | null>(null);
  const [reask, setReask] = useState<Reask | null>(null);
  const asked = useRef(false);
  const data = page.data;
  const current = data?.current ?? null;

  // FR-GOAL-27: one re-ask request per page load with a current goal.
  useEffect(() => {
    if (!current || asked.current) return;
    asked.current = true;
    void api
      .reask(courseId)
      .then((r) => setReask(r.reask))
      .catch(() => undefined);
  }, [api, courseId, current]);

  // When the page's panel gives way to the goal it approved, focus moves to the heading (never lost to body).
  const heading = useRef<HTMLHeadingElement>(null);
  const hadGoal = useRef<boolean | null>(null);
  useEffect(() => {
    if (!data) return;
    const has = current !== null;
    if (hadGoal.current === false && has) heading.current?.focus();
    hadGoal.current = has;
  }, [data, current]);

  const refresh = () => invalidate(courseId);
  const write = async (action: () => Promise<unknown>) => {
    setNotice(null);
    try {
      await action();
    } catch (e) {
      setNotice(message(codeOf(e), t));
    } finally {
      await refresh();
    }
  };

  if (page.isPending)
    return (
      <div className="page goal-page">
        <h1>{t('page.title')}</h1>
        <p role="status" className="muted">
          {t('page.loading')}
        </p>
      </div>
    );
  if (page.isError || !data) {
    const code = codeOf(page.error);
    return (
      <div className="page goal-page">
        <h1>{t('page.title')}</h1>
        {code === 'course_unknown' ? (
          <>
            <p>{t('page.unknown')}</p>
            <p>
              <Link to="/lessons">{t('page.to_list')}</Link>
            </p>
          </>
        ) : (
          <div className="state-actions">
            <p>{message(code, t)}</p>
            <Button variant="outline" color="neutral" onClick={() => void page.refetch()}>
              {t('panel.retry')}
            </Button>
          </div>
        )}
      </div>
    );
  }

  const lessons = (lessonList.data?.lessons ?? []).filter((l) => l.course_id === courseId).sort((a, b) => a.ordinal - b.ordinal);
  const titleOf = (lessonId: string) => lessons.find((l) => l.lesson_id === lessonId)?.title ?? t('page.lesson_gone');
  const canDelete = current !== null || data.versions.length > 0 || data.draft !== null;
  const handle = me.data?.handle ?? '';
  const when = (iso: string) => new Intl.DateTimeFormat(formatLocale, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(iso));

  const consentSwitch = (key: 'tutor' | 'compile', label: string) => {
    if (!current) return null;
    const textId = `${id}-consent-${key}`;
    return (
      <div className="goal-consent" key={key}>
        <label className="goal-check">
          <input
            type="checkbox"
            role="switch"
            checked={current.consent[key]}
            aria-describedby={textId}
            onChange={(e) => {
              const consent = { ...current.consent, [key]: e.target.checked };
              void write(() => api.version({ course_id: courseId, base_version: current.version, action: 'edit', fields: wholeBody(current, consent) }));
            }}
          />
          {label}
        </label>
        <p id={textId} className="goal-hint" lang={textLang(data.texts.consent[key])}>
          {data.texts.consent[key]}
        </p>
      </div>
    );
  };

  const confirmDelete = async () => {
    setDialogIssue(null);
    try {
      await api.remove(courseId, typed.trim());
      setDialog(null);
      setTyped('');
      setReask(null);
      await refresh();
    } catch (e) {
      const code = codeOf(e);
      setDialogIssue(code);
    }
  };

  return (
    <div className="page goal-page">
      <h1 ref={heading} tabIndex={-1}>
        {t('page.title')}
      </h1>
      {reask ? (
        <section className="goal-card" aria-label={t('reask.question_plain')}>
          <p lang={reask.statement ? textLang(reask.statement) : undefined}>
            {reask.statement ? t('reask.question', { statement: reask.statement }) : t('reask.question_plain')}
          </p>
          {reask.refocus ? <p className="goal-hint">{t('reask.refocus')}</p> : null}
          <div className="state-actions">
            {(['yes', 'adjust', 'drop_part'] as const).map((answer) => (
              <Button
                key={answer}
                variant={answer === 'yes' ? 'solid' : 'outline'}
                color={answer === 'yes' ? 'accent' : 'neutral'}
                onClick={() =>
                  void write(async () => {
                    await api.answerReask(reask.id, answer);
                    setReask(null);
                    if (answer !== 'yes') setEditing(true);
                  })
                }
              >
                {t(`reask.${answer}`)}
              </Button>
            ))}
          </div>
        </section>
      ) : null}
      {notice ? (
        <p className="goal-notice" role="status">
          {notice}
        </p>
      ) : null}

      {current ? (
        editing ? (
          <GoalEditor
            mode="page"
            initial={current}
            lessons={lessons.map((l) => ({ id: l.lesson_id, title: l.title }))}
            onCancel={() => setEditing(false)}
            onSubmit={async (fields) => {
              setNotice(null);
              try {
                await api.version({ course_id: courseId, base_version: current.version, action: 'edit', fields });
                setEditing(false);
              } catch (e) {
                const code = codeOf(e);
                setNotice(message(code, t));
                // A stale form must not be saved over the version another tab wrote: it closes on the re-read.
                if (code === 'version_stale') setEditing(false);
              } finally {
                await refresh();
              }
            }}
          />
        ) : (
          <section className="goal-current" aria-labelledby={`${id}-statement`}>
            <p id={`${id}-statement`} className="goal-statement" lang={textLang(current.statement)}>
              {current.statement}
            </p>
            <dl className="goal-fields">
              {PHRASING_KEYS.filter((k) => current[k]).map((k) => (
                <div key={k} className="goal-field-row">
                  <dt>{t(PHRASING_TERMS[k])}</dt>
                  <dd lang={textLang(current[k] ?? '')}>{current[k]}</dd>
                </div>
              ))}
              {current.use_contexts.map((u, i) => (
                <div key={`use-${i}`} className="goal-field-row">
                  <dt>{t('editor.where')}</dt>
                  <dd>{u.where}</dd>
                  <dt>{t('editor.how')}</dt>
                  <dd>{u.how}</dd>
                </div>
              ))}
              {current.goal_kind ? (
                <div className="goal-field-row">
                  <dt>{t('page.goal_kind')}</dt>
                  <dd>{t.enum('goal_kind', current.goal_kind)}</dd>
                </div>
              ) : null}
              {current.self_level ? (
                <div className="goal-field-row">
                  <dt>{t('page.self_level')}</dt>
                  <dd>{t.enum('self_level', current.self_level)}</dd>
                </div>
              ) : null}
              {current.focus_lessons.length > 0 ? (
                <div className="goal-field-row">
                  <dt>{t('page.focus_lessons')}</dt>
                  <dd>{current.focus_lessons.map(titleOf).join(', ')}</dd>
                </div>
              ) : null}
              {current.skip_lessons.length > 0 ? (
                <div className="goal-field-row">
                  <dt>{t('page.skip_lessons')}</dt>
                  <dd>{current.skip_lessons.map(titleOf).join(', ')}</dd>
                </div>
              ) : null}
            </dl>
            {data.flags.no_focus ? <p className="goal-note">{t('page.flag.no_focus')}</p> : null}
            {data.flags.most_not_needed ? <p className="goal-note">{t('page.flag.most_not_needed')}</p> : null}
            {data.flags.refocus ? <p className="goal-note">{t('page.flag.refocus')}</p> : null}
            {consentSwitch('tutor', t('editor.consent_tutor'))}
            {consentSwitch('compile', t('editor.consent_compile'))}
            <div className="state-actions">
              <Button variant="outline" color="neutral" onClick={() => setEditing(true)}>
                {t('page.edit')}
              </Button>
              <Button variant="outline" color="neutral" onClick={() => setDialog('withdraw')}>
                {t('page.withdraw')}
              </Button>
            </div>
          </section>
        )
      ) : (
        <p>{t('page.none')}</p>
      )}

      {data.draft || !current ? (
        <>
          {current && data.draft ? <p className="goal-note">{t('page.open_draft')}</p> : null}
          <IntakePanel api={api} goalKey={{ course_id: courseId }} language={language} resumable={data.draft !== null} />
        </>
      ) : null}

      {current && lessons.length > 0 ? (
        <section className="goal-lessons" aria-labelledby={`${id}-lessons`}>
          <h2 id={`${id}-lessons`}>{t('page.lessons')}</h2>
          <ol className="goal-lesson-list">
            {lessons.map((l) => {
              const focus = current.focus_lessons.includes(l.lesson_id);
              const skip = current.skip_lessons.includes(l.lesson_id);
              return (
                <li key={l.lesson_id} className="goal-lesson">
                  <span lang={textLang(l.title)}>{l.title}</span>
                  {focus ? <span className="chip">{t('flag.focus')}</span> : null}
                  {skip ? <span className="chip">{t('flag.not_needed')}</span> : null}
                  {skip && !l.done ? (
                    <p className="goal-hint goal-offer">
                      <span>{t('page.offer_delete')}</span> <a href={`/#course-${courseId}`}>{t('page.offer_link')}</a>
                    </p>
                  ) : null}
                </li>
              );
            })}
          </ol>
        </section>
      ) : null}

      {data.versions.length > 0 ? (
        <section className="goal-versions" aria-labelledby={`${id}-versions`}>
          <h2 id={`${id}-versions`}>{t('page.versions')}</h2>
          <ol className="goal-version-list">
            {data.versions.map((row) => (
              <li key={row.version}>
                {t('page.version_row', {
                  version: String(row.version),
                  state: t.enum('state', row.state),
                  source: t.enum('source', row.source),
                  when: when(row.approved_at ?? row.created_at),
                })}
              </li>
            ))}
          </ol>
        </section>
      ) : null}

      <div className="goal-export">
        <p className="goal-hint">{t('page.download_note')}</p>
        <div className="state-actions">
          <Button variant="ghost" color="neutral" onClick={() => download(data)}>
            {t('page.download')}
          </Button>
          {canDelete ? (
            <Button
              variant="ghost"
              color="neutral"
              onClick={() => {
                setTyped('');
                setDialogIssue(null);
                setDialog('delete');
              }}
            >
              {t('page.delete')}
            </Button>
          ) : null}
        </div>
      </div>

      <GoalDialog
        open={dialog === 'withdraw'}
        title={t('page.withdraw_title')}
        confirmLabel={t('page.withdraw_confirm')}
        t={t}
        onClose={() => setDialog(null)}
        onConfirm={() => {
          if (!current) return;
          setDialog(null);
          setReask(null);
          void write(() => api.version({ course_id: courseId, base_version: current.version, action: 'withdraw' }));
        }}
      >
        <p>{data.texts.notices.withdraw}</p>
      </GoalDialog>
      <GoalDialog
        open={dialog === 'delete'}
        title={t('page.delete_title')}
        confirmLabel={t('page.delete_confirm')}
        danger
        disabled={handle === '' || typed.trim() !== handle}
        t={t}
        onClose={() => setDialog(null)}
        onConfirm={() => void confirmDelete()}
      >
        <p>{data.texts.notices.delete}</p>
        <p>{data.texts.notices.withdraw}</p>
        <p className="goal-field">
          <label htmlFor={`${id}-confirm`}>{t('page.delete_type', { handle })}</label>
          <input id={`${id}-confirm`} type="text" value={typed} autoComplete="off" spellCheck={false} onChange={(e) => setTyped(e.target.value)} />
        </p>
        {dialogIssue === 'reauth_required' ? (
          <p className="goal-error">
            <span>{message(dialogIssue, t)}</span> <a href="/api/auth/signin?next=/settings">{t('reauth.link')}</a>
          </p>
        ) : dialogIssue ? (
          <p className="goal-error">{message(dialogIssue, t)}</p>
        ) : null}
      </GoalDialog>
    </div>
  );
}

export default GoalPage;

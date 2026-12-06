// The goal editor (SRV-GOAL FR-GOAL-28), at Q8 (`mode: 'q8'`, FR-GOAL-11's approve body) and on the goal page
// (`mode: 'page'`, FR-GOAL-14's whole version body). Values are trimmed, empty phrasing fields sent as null, chips as
// null for "Not set", a use context with both parts empty dropped; caps are counted in code points.
import { Button } from '@acme/ui/button';
import { useId, useState, type FormEvent } from 'react';
import { textLang } from '../ui/i18n';
import { PHRASING_KEYS, type ConsentTexts, type Phrasing } from './api';
import { useGoalT } from './hooks';
import { LessonPicks, type PickLesson } from './LessonPicks';

export const CAPS = { text: 500, where: 120, how: 200, uses: 3 } as const;
export const GOAL_KINDS = ['apply_at_work', 'own_project', 'exam', 'career_change', 'teach_others', 'curiosity', 'other'] as const;
export const SELF_LEVELS = ['new', 'some', 'practiced'] as const;

export interface EditorInitial {
  statement: string | null;
  outcome: string | null;
  why: string | null;
  evidence: string | null;
  experience: string | null;
  obstacle: string | null;
  if_then: string | null;
  use_contexts: ReadonlyArray<{ where: string; how: string }>;
  goal_kind: string | null;
  self_level: string | null;
  focus_lessons: readonly string[];
  skip_lessons: readonly string[];
  consent?: { tutor: boolean; compile: boolean };
}

const points = (s: string) => [...s].length;

type FieldKey = 'statement' | Phrasing | `where-${number}` | `how-${number}`;

export function GoalEditor({
  mode,
  initial,
  lessons,
  consentTexts,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  mode: 'q8' | 'page';
  initial: EditorInitial;
  lessons?: readonly PickLesson[];
  consentTexts?: Pick<ConsentTexts, 'tutor' | 'compile'> | undefined;
  submitLabel?: string;
  onSubmit: (body: Record<string, unknown>) => Promise<void>;
  onCancel?: () => void;
}) {
  const t = useGoalT();
  const id = useId();
  const [statement, setStatement] = useState(initial.statement ?? '');
  const [phrasing, setPhrasing] = useState<Record<Phrasing, string>>(
    () => Object.fromEntries(PHRASING_KEYS.map((k) => [k, initial[k] ?? ''])) as Record<Phrasing, string>,
  );
  const [uses, setUses] = useState(() => initial.use_contexts.map((u) => ({ where: u.where, how: u.how })));
  const [kind, setKind] = useState(initial.goal_kind ?? '');
  const [level, setLevel] = useState(initial.self_level ?? '');
  const [focus, setFocus] = useState<string[]>([...initial.focus_lessons]);
  const [skip, setSkip] = useState<string[]>([...initial.skip_lessons]);
  // Q8's consent boxes start unchecked (ADR-0046 open question 3); the page keeps the version's flags.
  const [tutor, setTutor] = useState(false);
  const [compile, setCompile] = useState(false);
  const [errors, setErrors] = useState<Partial<Record<FieldKey, string>>>({});
  const [busy, setBusy] = useState(false);

  const check = (): Partial<Record<FieldKey, string>> => {
    const out: Partial<Record<FieldKey, string>> = {};
    const s = statement.trim();
    if (points(s) < 1 || points(s) > CAPS.text) out.statement = t('editor.cap', { n: String(CAPS.text) });
    for (const k of PHRASING_KEYS) if (points(phrasing[k].trim()) > CAPS.text) out[k] = t('editor.cap_optional', { n: String(CAPS.text) });
    uses.forEach((u, i) => {
      if (points(u.where.trim()) > CAPS.where) out[`where-${i}`] = t('editor.cap_optional', { n: String(CAPS.where) });
      if (points(u.how.trim()) > CAPS.how) out[`how-${i}`] = t('editor.cap_optional', { n: String(CAPS.how) });
    });
    return out;
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const found = check();
    setErrors(found);
    if (Object.keys(found).length > 0 || busy) return;
    const text = Object.fromEntries(PHRASING_KEYS.map((k) => [k, phrasing[k].trim() === '' ? null : phrasing[k].trim()]));
    const contexts = uses.map((u) => ({ where: u.where.trim(), how: u.how.trim() })).filter((u) => u.where !== '' || u.how !== '');
    const common = {
      statement: statement.trim(),
      ...text,
      use_contexts: contexts,
      goal_kind: kind === '' ? null : kind,
      self_level: level === '' ? null : level,
    };
    const body =
      mode === 'q8'
        ? { ...common, consent_tutor: tutor, consent_compile: compile }
        : { ...common, focus_lessons: focus, skip_lessons: skip, consent: initial.consent ?? { tutor: false, compile: false } };
    setBusy(true);
    try {
      await onSubmit(body);
    } finally {
      setBusy(false);
    }
  };

  const area = (key: FieldKey, label: string, value: string, set: (v: string) => void, cap: number, rows = 2) => {
    const errId = `${id}-${key}-error`;
    const err = errors[key];
    return (
      <div className="goal-field" key={key}>
        <label htmlFor={`${id}-${key}`}>{label}</label>
        <textarea
          id={`${id}-${key}`}
          rows={rows}
          maxLength={cap}
          value={value}
          lang={value ? textLang(value) : undefined}
          aria-invalid={err ? 'true' : undefined}
          aria-describedby={err ? errId : undefined}
          onChange={(e) => set(e.target.value)}
        />
        {err ? (
          <p id={errId} className="goal-error">
            {err}
          </p>
        ) : null}
      </div>
    );
  };
  const line = (key: FieldKey, label: string, value: string, set: (v: string) => void, cap: number) => {
    const errId = `${id}-${key}-error`;
    const err = errors[key];
    return (
      <div className="goal-field" key={key}>
        <label htmlFor={`${id}-${key}`}>{label}</label>
        <input
          id={`${id}-${key}`}
          type="text"
          maxLength={cap}
          value={value}
          aria-invalid={err ? 'true' : undefined}
          aria-describedby={err ? errId : undefined}
          onChange={(e) => set(e.target.value)}
        />
        {err ? (
          <p id={errId} className="goal-error">
            {err}
          </p>
        ) : null}
      </div>
    );
  };
  const select = (label: string, value: string, set: (v: string) => void, values: readonly string[], name: 'goal_kind' | 'self_level') => (
    <div className="goal-field">
      <label htmlFor={`${id}-${name}`}>{label}</label>
      <select id={`${id}-${name}`} value={value} onChange={(e) => set(e.target.value)}>
        <option value="">{t('panel.chips.none')}</option>
        {values.map((v) => (
          <option key={v} value={v}>
            {t.enum(name, v)}
          </option>
        ))}
      </select>
    </div>
  );
  const consentBox = (checked: boolean, set: (v: boolean) => void, label: string, text: string | undefined, key: string) => (
    <div className="goal-consent" key={key}>
      <label className="goal-check">
        <input type="checkbox" checked={checked} aria-describedby={text ? `${id}-${key}-text` : undefined} onChange={(e) => set(e.target.checked)} />
        {label}
      </label>
      {text ? (
        <p id={`${id}-${key}-text`} className="goal-hint">
          {text}
        </p>
      ) : null}
    </div>
  );

  return (
    <form className="goal-editor" noValidate onSubmit={(e) => void submit(e)}>
      {area('statement', t('editor.statement'), statement, setStatement, CAPS.text, 3)}
      {PHRASING_KEYS.map((k) => area(k, t(`editor.${k}`), phrasing[k], (v) => setPhrasing((p) => ({ ...p, [k]: v })), CAPS.text))}
      <fieldset className="goal-uses">
        <legend>{t('editor.uses')}</legend>
        {uses.map((u, i) => (
          <div className="goal-use" key={i}>
            {line(`where-${i}`, t('editor.where'), u.where, (v) => setUses((all) => all.map((x, j) => (j === i ? { ...x, where: v } : x))), CAPS.where)}
            {line(`how-${i}`, t('editor.how'), u.how, (v) => setUses((all) => all.map((x, j) => (j === i ? { ...x, how: v } : x))), CAPS.how)}
            <Button type="button" variant="ghost" color="neutral" size="sm" onClick={() => setUses((all) => all.filter((_, j) => j !== i))}>
              {t('editor.remove_use')}
            </Button>
          </div>
        ))}
        {uses.length < CAPS.uses ? (
          <Button type="button" variant="outline" color="neutral" size="sm" onClick={() => setUses((all) => [...all, { where: '', how: '' }])}>
            {t('editor.add_use')}
          </Button>
        ) : null}
      </fieldset>
      <div className="goal-selects">
        {select(t('editor.goal_kind'), kind, setKind, GOAL_KINDS, 'goal_kind')}
        {select(t('editor.self_level'), level, setLevel, SELF_LEVELS, 'self_level')}
      </div>
      {mode === 'page' && lessons ? (
        <LessonPicks
          lessons={lessons}
          focus={focus}
          skip={skip}
          legend={t('editor.lessons')}
          onChange={(f, s) => {
            setFocus(f);
            setSkip(s);
          }}
        />
      ) : null}
      {mode === 'q8' ? (
        <>
          {consentBox(tutor, setTutor, t('editor.consent_tutor'), consentTexts?.tutor, 'tutor')}
          {consentBox(compile, setCompile, t('editor.consent_compile'), consentTexts?.compile, 'compile')}
        </>
      ) : null}
      <div className="state-actions">
        <Button type="submit" disabled={busy}>
          {submitLabel ?? t('editor.save')}
        </Button>
        {onCancel ? (
          <Button type="button" variant="outline" color="neutral" onClick={onCancel}>
            {t('editor.cancel')}
          </Button>
        ) : null}
      </div>
    </form>
  );
}

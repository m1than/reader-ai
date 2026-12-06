// SRV-GOAL's web client (FR-GOAL-25): one method per goal route, same-origin requests, every 2xx body validated at run
// time against the exact shapes the routes answer (VEC-GOAL-9), errors as ApiError codes. A 401 other than
// `reauth_required` also calls the shell's sign-in hook.
import * as v from 'valibot';
import { ApiError } from '../app/api';

const str = v.string();
const nstr = v.nullable(v.string());
const int = v.number();

const Lesson = v.strictObject({ id: str, ordinal: int, title: str });
const Use = v.strictObject({ where: str, how: str });
const PHRASING = ['outcome', 'why', 'evidence', 'experience', 'obstacle', 'if_then'] as const;
const phrasing = Object.fromEntries(PHRASING.map((k) => [k, nstr])) as Record<(typeof PHRASING)[number], typeof nstr>;
const Fields = v.strictObject({
  ...phrasing,
  use_contexts: v.array(Use),
  goal_kind: nstr,
  self_level: nstr,
  focus_lessons: v.array(str),
  skip_lessons: v.array(str),
});
const viewEntries = {
  intake_id: str,
  step: int,
  phase: v.picklist(['ask', 'pending', 'form', 'wait_course', 'summary_pending', 'summary', 'closed']),
  slot: str,
  kind: v.picklist(['frame', 'text', 'form', 'pick', 'confirm']),
  probe: int,
  text: nstr,
  by: nstr,
  probes_left: int,
  skippable: v.boolean(),
  chips: v.record(str, v.array(str)),
  lessons: v.nullable(v.array(Lesson)),
  turns: int,
  consent_intake: v.boolean(),
  cap: v.nullable(v.picklist(['turns', 'time'])),
  statement_draft: nstr,
  fields: v.nullable(Fields),
};
const ConsentTexts = v.strictObject({ intake: str, tutor: str, compile: str });
const View = v.strictObject(viewEntries);
const StartView = v.strictObject({ ...viewEntries, frame: str, consent_texts: ConsentTexts });

const Current = v.strictObject({
  version: int,
  source: str,
  statement: str,
  ...phrasing,
  use_contexts: v.array(Use),
  goal_kind: nstr,
  self_level: nstr,
  focus_lessons: v.array(str),
  skip_lessons: v.array(str),
  consent: v.strictObject({ tutor: v.boolean(), compile: v.boolean() }),
  approved_at: str,
  dropped: int,
});
const Page = v.strictObject({
  course_id: str,
  current: v.nullable(Current),
  draft: v.nullable(v.strictObject({ intake_id: str, phase: str })),
  reask: v.nullable(v.strictObject({ id: str, trigger: str })),
  versions: v.array(v.strictObject({ version: int, state: str, source: str, created_at: str, approved_at: nstr })),
  flags: v.strictObject({ no_focus: v.boolean(), most_not_needed: v.boolean(), refocus: v.boolean() }),
  texts: v.strictObject({ consent: ConsentTexts, notices: v.strictObject({ withdraw: str, delete: str, course_delete: str }) }),
});
const Reask = v.strictObject({
  reask: v.nullable(v.strictObject({ id: str, trigger: str, statement: nstr, refocus: v.boolean() })),
});
const ReaskAnswer = v.strictObject({ id: str, answer: v.picklist(['yes', 'adjust', 'drop_part']), version: v.nullable(int) });
const Attach = v.union([v.strictObject({ attached: v.literal(true), intake_id: str }), v.strictObject({ attached: v.literal(false) })]);
const Version = v.strictObject({ version: int });
const Courses = v.looseObject({ courses: v.array(v.looseObject({ course_id: str, material_id: v.optional(nstr, null) })) });

export type View = v.InferOutput<typeof View>;
export type StartView = v.InferOutput<typeof StartView>;
export type Fields = v.InferOutput<typeof Fields>;
export type Current = v.InferOutput<typeof Current>;
export type GoalPageBody = v.InferOutput<typeof Page>;
export type ConsentTexts = v.InferOutput<typeof ConsentTexts>;
export type Phrasing = (typeof PHRASING)[number];
export const PHRASING_KEYS = PHRASING;

export type Language = 'ru' | 'en';
export type StartBody =
  | { material_id: string; course_title: string; language: Language; consent_intake: boolean }
  | { course_id: string; language: Language; consent_intake: boolean };
export type StepBody = { step: number } & Record<string, unknown>;
export type VersionBody =
  | { course_id: string; base_version: number | null; action: 'withdraw' }
  | { course_id: string; base_version: number | null; action: 'edit'; fields: Record<string, unknown> };

export interface GoalApi {
  start(body: StartBody): Promise<StartView>;
  intake(id: string): Promise<View>;
  step(id: string, body: StepBody): Promise<View>;
  consent(id: string, intake: boolean): Promise<View>;
  done(id: string): Promise<View>;
  redo(id: string, slot: string): Promise<View>;
  approve(id: string, body: Record<string, unknown>): Promise<{ version: number }>;
  attach(materialId: string, courseId: string): Promise<v.InferOutput<typeof Attach>>;
  page(courseId: string, language: Language): Promise<GoalPageBody>;
  version(body: VersionBody): Promise<{ version: number }>;
  reask(courseId: string): Promise<v.InferOutput<typeof Reask>>;
  answerReask(id: string, answer: 'yes' | 'adjust' | 'drop_part'): Promise<v.InferOutput<typeof ReaskAnswer>>;
  remove(courseId: string, confirm: string): Promise<void>;
  courseMaterial(courseId: string): Promise<string | null>;
}

export interface GoalApiDeps {
  fetch: typeof fetch;
  onUnauthorized: () => void;
}

const seg = encodeURIComponent;

export const createGoalApi = (deps: GoalApiDeps): GoalApi => {
  const call = async <T>(method: 'GET' | 'POST' | 'DELETE', path: string, schema: v.GenericSchema<unknown, T> | null, body?: unknown): Promise<T> => {
    const init: RequestInit = { method, credentials: 'same-origin' };
    if (body !== undefined) {
      init.body = JSON.stringify(body);
      init.headers = { 'Content-Type': 'application/json' };
    }
    let res: Response;
    try {
      res = await deps.fetch(path, init);
    } catch {
      throw new ApiError(0, 'network');
    }
    if (!res.ok) {
      const err = (await res.json().catch(() => null)) as { error?: unknown } | null;
      const code = typeof err?.error === 'string' ? err.error : `http_${res.status}`;
      if (res.status === 401 && code !== 'reauth_required') deps.onUnauthorized();
      throw new ApiError(res.status, code);
    }
    if (schema === null) return undefined as T;
    const parsed = v.safeParse(schema, await res.json().catch(() => undefined));
    if (!parsed.success) throw new ApiError(res.status, 'bad_response');
    return parsed.output;
  };
  const intakePath = (id: string, action = '') => `/api/goal/intakes/${seg(id)}${action}`;
  return {
    start: (body) => call('POST', '/api/goal/intakes', StartView, 'course_id' in body ? { course_id: body.course_id, course_title: '', language: body.language, consent_intake: body.consent_intake } : body),
    intake: (id) => call('GET', intakePath(id), View),
    step: (id, body) => call('POST', intakePath(id, '/steps'), View, body),
    consent: (id, intake) => call('POST', intakePath(id, '/consent'), View, { intake }),
    done: (id) => call('POST', intakePath(id, '/done'), View, {}),
    redo: (id, slot) => call('POST', intakePath(id, '/redo'), View, { slot }),
    approve: (id, body) => call('POST', intakePath(id, '/approve'), Version, body),
    attach: (materialId, courseId) => call('POST', '/api/goal/attach', Attach, { material_id: materialId, course_id: courseId }),
    page: (courseId, language) => call('GET', `/api/goal?${new URLSearchParams({ course_id: courseId, language })}`, Page),
    version: (body) => call('POST', '/api/goal/versions', Version, body),
    reask: (courseId) => call('POST', '/api/goal/reasks', Reask, { course_id: courseId }),
    answerReask: (id, answer) => call('POST', `/api/goal/reasks/${seg(id)}`, ReaskAnswer, { answer }),
    remove: (courseId, confirm) => call('DELETE', `/api/goal?${new URLSearchParams({ course_id: courseId })}`, null, { confirm }),
    courseMaterial: async (courseId) => {
      const list = await call('GET', '/api/courses', Courses);
      return list.courses.find((c) => c.course_id === courseId)?.material_id ?? null;
    },
  };
};

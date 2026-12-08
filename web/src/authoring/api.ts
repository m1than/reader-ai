// WEB-AUTHORING's client (REF-AUTHORING-1, REF-AUTHORING-2): the G1 and G2 routes of SRV-PIPELINE, same-origin, every
// response checked at run time (WEB-UI's client pattern). Errors are ApiError with the server's `error` code; a network
// failure is status 0 and code `network`.
import * as v from 'valibot';
import { ApiError, type ApiDeps } from '../app/api';

const str = v.string();
const sha = v.pipe(str, v.regex(/^[0-9a-f]{64}$/));

const SectorView = v.looseObject({ id: str, title: str, lessons: v.array(str) });
const Approved = v.looseObject({ version: v.number(), sectors: v.array(SectorView), approved_at: str });
const Member = v.object({ plan_lesson_id: str, lesson_id: str, title: str });
const PROPOSAL_STATES = ['drafting', 'proposed', 'approved', 'rejected', 'withdrawn', 'refused', 'failed'] as const;
const Proposal = v.looseObject({
  id: str,
  state: v.picklist(PROPOSAL_STATES),
  sectors: v.array(SectorView),
  cost_usd: str,
  outline_cut: v.number(),
  created_at: str,
  decided_at: v.optional(v.nullable(str)),
  refused: v.optional(v.nullable(str)),
});
const Sectors = v.object({ approved: v.nullable(Approved), proposals: v.array(Proposal), lessons: v.array(Member) });

const G2 = v.looseObject({
  publishable: v.boolean(),
  failing: v.array(str),
  blocking_open: v.number(),
  labs_sha256: v.optional(v.nullable(str)),
  prerequisites: v.optional(v.unknown()),
  withdrawn: v.optional(v.number()),
});
// SRV-PIPELINE FR-PIPELINE-11, -36: `g2_state` is read as received; the screens map an unknown value to null.
const Run = v.looseObject({
  run_id: str,
  lesson_id: str,
  state: str,
  cap_usd: str,
  steps: v.array(v.looseObject({ step: v.number(), stage: str, status: v.optional(v.string()) })),
  spent_usd: str,
  refusals: v.array(str),
  latest_sha256: v.nullable(sha),
  error: v.optional(v.nullable(str)),
  g2_state: v.optional(v.nullable(str)),
  g2: v.optional(v.nullable(G2)),
});
const Published = v.object({ published_sha256: sha });

export type SectorView = v.InferOutput<typeof SectorView>;
export type Approved = v.InferOutput<typeof Approved>;
export type Member = v.InferOutput<typeof Member>;
export type ProposalState = (typeof PROPOSAL_STATES)[number];
export type Proposal = v.InferOutput<typeof Proposal>;
export type Sectors = v.InferOutput<typeof Sectors>;
export type G2 = v.InferOutput<typeof G2>;
export type RunBody = v.InferOutput<typeof Run>;

/** Every route the two screens call. Tests substitute a fake; the app uses `createAuthoringPort`. */
export interface AuthoringPort {
  sectors(courseId: string): Promise<Sectors>;
  propose(courseId: string): Promise<Proposal>;
  decide(proposalId: string, approve: boolean): Promise<Proposal>;
  run(runId: string): Promise<RunBody>;
  /** The lesson's newest run, or null when it has none (404). */
  latestCompile(lessonId: string): Promise<RunBody | null>;
  publish(runId: string): Promise<{ published_sha256: string }>;
}

const seg = encodeURIComponent;

export const createAuthoringPort = (deps: ApiDeps): AuthoringPort => {
  const call = async <T>(method: 'GET' | 'POST', path: string, schema: v.GenericSchema<unknown, T>, body?: unknown): Promise<T> => {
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
    if (res.status === 401) {
      deps.onUnauthorized();
      throw new ApiError(401, 'unauthenticated');
    }
    if (!res.ok) {
      const err = (await res.json().catch(() => null)) as { error?: unknown } | null;
      throw new ApiError(res.status, typeof err?.error === 'string' ? err.error : `http_${res.status}`);
    }
    const parsed = v.safeParse(schema, await res.json().catch(() => undefined));
    if (!parsed.success) throw new ApiError(res.status, 'bad_response');
    return parsed.output as T;
  };

  return {
    sectors: (courseId) => call('GET', `/api/courses/${seg(courseId)}/sectors`, Sectors),
    propose: (courseId) => call('POST', `/api/courses/${seg(courseId)}/sectors/proposals`, Proposal),
    decide: (proposalId, approve) =>
      call('POST', `/api/sectors/proposals/${seg(proposalId)}/${approve ? 'approve' : 'reject'}`, Proposal),
    run: (runId) => call('GET', `/api/compiles/${seg(runId)}`, Run),
    latestCompile: async (lessonId) => {
      try {
        return await call('GET', `/api/lessons/${seg(lessonId)}/compile`, Run);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
    publish: (runId) => call('POST', `/api/compiles/${seg(runId)}/publish`, Published),
  };
};

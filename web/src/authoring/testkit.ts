// Test support for WEB-AUTHORING's screens (no network): a fake AuthoringPort that records every call as
// "<method> <args>" and answers from the overrides, plus builders for the bodies the server returns. Shared by the
// unit tests of web/src/authoring/**; the screens never import it.
import { ApiError } from '../app/api';
import type { AuthoringPort, Member, Proposal, RunBody, Sectors } from './api';

export const SHA = '1'.repeat(64);
export const EMPTY: Sectors = { approved: null, proposals: [], lessons: [] };

export const member = (plan: string, id: string, title: string): Member => ({ plan_lesson_id: plan, lesson_id: id, title });

export const proposal = (over: Partial<Proposal> = {}): Proposal => ({
  id: 'p-1',
  state: 'proposed',
  sectors: [{ id: 'basics', title: 'Basics', lessons: ['L01', 'L02'] }],
  cost_usd: '0.21',
  outline_cut: 0,
  created_at: '2026-12-08T09:00:00Z',
  decided_at: null,
  refused: null,
  ...over,
});

export const run = (over: Partial<RunBody> = {}): RunBody => ({
  run_id: 'run-1',
  lesson_id: 'w02',
  state: 'converged',
  cap_usd: '8.00',
  steps: [{ step: 1, stage: 'draft' }],
  spent_usd: '1.20',
  refusals: [],
  latest_sha256: SHA,
  error: null,
  g2_state: 'waiting',
  g2: { publishable: true, failing: [], blocking_open: 0 },
  ...over,
});

export const apiError = (status: number, code: string): ApiError => new ApiError(status, code);

export type FakePort = AuthoringPort & { readonly calls: string[] };

/** A port whose every method records its call; an override replaces an answer (it may throw an ApiError). */
export const fakePort = (impl: Partial<AuthoringPort> = {}): FakePort => {
  const calls: string[] = [];
  return {
    calls,
    sectors: async (course) => {
      calls.push(`sectors ${course}`);
      return impl.sectors ? impl.sectors(course) : EMPTY;
    },
    propose: async (course) => {
      calls.push(`propose ${course}`);
      return impl.propose ? impl.propose(course) : proposal({ state: 'drafting', sectors: [] });
    },
    decide: async (id, approve) => {
      calls.push(`decide ${id} ${approve ? 'approve' : 'reject'}`);
      return impl.decide ? impl.decide(id, approve) : proposal({ id, state: approve ? 'approved' : 'rejected' });
    },
    run: async (runId) => {
      calls.push(`run ${runId}`);
      return impl.run ? impl.run(runId) : run({ run_id: runId });
    },
    latestCompile: async (lessonId) => {
      calls.push(`latestCompile ${lessonId}`);
      // The default newest run is the fixture run itself (run-1): the stale rule reads it as "the same run".
      return impl.latestCompile ? impl.latestCompile(lessonId) : run({ lesson_id: lessonId });
    },
    publish: async (runId) => {
      calls.push(`publish ${runId}`);
      return impl.publish ? impl.publish(runId) : { published_sha256: SHA };
    },
  };
};

/** Resolves on the next macrotask: lets pending state updates of the screen settle under fake timers too. */
export const settle = () => new Promise<void>((resolve) => setTimeout(resolve, 0));

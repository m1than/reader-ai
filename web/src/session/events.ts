// WEB-SESSION FR-SESSION-3: one poster for every learner event of the session. One event per request; the five
// client-id kinds carry a version-4 id made once per action; the diagram kinds carry none. Each kind's keys are the
// listed ones and nothing else (server-derived keys are never sent).
import { errorText } from './errors';
import type { EventResult } from './api';
import { isOk } from './session';

export const CLIENT_ID_KINDS = ['answer', 'recall_rating', 'lab_run', 'dispute', 'decline'] as const;
export const DIAGRAM_KINDS = ['diagram_shown', 'diagram_drawn'] as const;
export type EventKind = (typeof CLIENT_ID_KINDS)[number] | (typeof DIAGRAM_KINDS)[number];

/** The keys each kind may send (SRV-LEARNER's event_contract). */
const KEYS: Record<EventKind, readonly string[]> = {
  answer: ['cell_id', 'item_id', 'serve_id', 'response', 'self_verdict'],
  recall_rating: ['cell_id', 'item_id', 'rating'],
  lab_run: ['cell_id'],
  dispute: ['statement_id', 'reason'],
  decline: ['route_id'],
  diagram_shown: ['cell_id', 'diagram_id'],
  diagram_drawn: ['cell_id', 'diagram_id'],
};

export type EventFields = { session_id: string } & Record<string, unknown>;
export type LearnerEvent = { kind: EventKind; session_id: string; id?: string } & Record<string, unknown>;

/** The body of one event: the kind's keys that the fields give (a missing key is not sent). A recall rating's item is its
 * cell; a client-id kind gets a new version-4 id. */
export const buildEvent = (kind: EventKind, fields: EventFields): LearnerEvent => {
  const source: Record<string, unknown> = kind === 'recall_rating' && fields.item_id === undefined ? { ...fields, item_id: fields.cell_id } : fields;
  const event: Record<string, unknown> = { kind, session_id: fields.session_id };
  for (const key of KEYS[kind]) {
    if (source[key] !== undefined) event[key] = source[key];
  }
  if ((CLIENT_ID_KINDS as readonly string[]).includes(kind)) event.id = crypto.randomUUID();
  return event as LearnerEvent;
};

/** A post's result as the module shows it. */
export type PostResult =
  | { status: 'inserted' | 'duplicate'; outcome?: 'correct' | 'wrong' | 'skipped' | undefined; attempt?: number | undefined; served_as?: string | undefined }
  | { status: 'refused'; code: string; text: string }
  | { status: 'failed'; code?: string | undefined };

/** What a view needs of a post's reply: its status and, for a machine-graded answer, its outcome. */
export interface PostReply {
  status: string;
  outcome?: string | undefined;
  attempt?: number | undefined;
  code?: string | undefined;
}

export interface PosterApi {
  /** The route's status and body (an error body carries `error`); the poster reads `results[0]`. */
  postEvents: (body: { events: LearnerEvent[] }) => Promise<{ status: number; body?: unknown }>;
}

export interface Poster {
  post: (event: LearnerEvent) => Promise<PostResult>;
}

/** One request per event. A retry is the caller's (the queue resends the same body). */
export const createPoster = ({ api }: { api: PosterApi }): Poster => ({
  async post(event) {
    const r = await api.postEvents({ events: [event] });
    if (!isOk(r)) {
      const error = (r.body as { error?: string } | undefined)?.error;
      return error === undefined ? { status: 'failed' } : { status: 'failed', code: error };
    }
    const result = (r.body as { results?: EventResult[] } | undefined)?.results?.[0];
    if (!result) return { status: 'failed' };
    if (result.status === 'refused') {
      const code = result.code ?? 'generic';
      return { status: 'refused', code, text: errorText(code) };
    }
    return { status: result.status, outcome: result.outcome, attempt: result.attempt, served_as: result.served_as };
  },
});

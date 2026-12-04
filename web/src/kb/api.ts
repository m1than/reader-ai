// WEB-KB: the client of SRV-KB FR-KB-12's owner routes, built from the shell's fetch and 401 hook (Services.http).
// Every response is validated before use; a 401 goes to the shell's sign-in redirect (WEB-UI FR-UI-5).
import * as v from 'valibot';
import { ApiError, type ApiDeps } from '../app/api';

const count = v.pipe(v.number(), v.integer(), v.minValue(0));
const Batch = v.object({
  id: v.string(),
  lesson_id: v.nullable(v.string()),
  lesson_title: v.nullable(v.string()),
  created_at: v.string(),
  concepts: count,
  aliases: count,
  edges: count,
});
const Batches = v.object({ version: count, batches: v.array(Batch) });
// Only SRV-KB FR-KB-4's kinds and reasons: an unknown one is a bad response, never server text on screen.
const Drop = v.object({
  version: count,
  kind: v.picklist(['concept', 'alias', 'edge']),
  item: v.union([v.string(), v.tuple([v.string(), v.string()])]),
  reason: v.picklist(['duplicate', 'unknown', 'conflict', 'cycle']),
});
const Detail = v.object({
  id: v.string(),
  concepts: v.array(v.object({ id: v.string(), label: v.string() })),
  aliases: v.array(v.object({ alias: v.string(), concept_id: v.string() })),
  edges: v.array(v.object({ concept_id: v.string(), requires_id: v.string(), source: v.nullable(v.string()) })),
  dropped: v.array(Drop),
  restored: v.array(Drop),
});
const Decision = v.object({ version: count, dropped: v.array(Drop), restored: v.array(Drop) });

export type KbBatch = v.InferOutput<typeof Batch>;
export type KbBatches = v.InferOutput<typeof Batches>;
export type KbDetail = v.InferOutput<typeof Detail>;
export type KbDrop = v.InferOutput<typeof Drop>;
export type KbDecision = v.InferOutput<typeof Decision>;

const BATCHES = '/api/kb/batches';

export const createKbApi = (deps: ApiDeps) => {
  const call = async <T>(method: 'GET' | 'POST', path: string, schema: v.GenericSchema<unknown, T>): Promise<T> => {
    const init: RequestInit = { method, credentials: 'same-origin' };
    if (method === 'POST') {
      init.body = '{}';
      init.headers = { 'Content-Type': 'application/json' };
    }
    let res: Response;
    try {
      res = await deps.fetch(path, init);
    } catch {
      throw new ApiError(0, 'network');
    }
    const body = (await res.json().catch(() => undefined)) as unknown;
    if (!res.ok) {
      const err = body as { error?: unknown } | undefined;
      if (res.status === 401) deps.onUnauthorized();
      throw new ApiError(res.status, typeof err?.error === 'string' ? err.error : `http_${res.status}`);
    }
    const parsed = v.safeParse(schema, body);
    if (!parsed.success) throw new ApiError(res.status, 'bad_response');
    return parsed.output;
  };
  const one = (id: string) => `${BATCHES}/${encodeURIComponent(id)}`;
  return {
    list: () => call('GET', BATCHES, Batches),
    detail: (id: string) => call('GET', one(id), Detail),
    decide: (id: string, approve: boolean) => call('POST', `${one(id)}/${approve ? 'approve' : 'reject'}`, Decision),
  };
};

export type KbApi = ReturnType<typeof createKbApi>;

export const KB_KEY = ['kb', 'batches'] as const;

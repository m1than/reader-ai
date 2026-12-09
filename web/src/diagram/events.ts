// WEB-DIAGRAM FR-DIAGRAM-13: the client side of `diagram_shown` and `diagram_drawn` (ADR-0047 Decision 6). The bodies
// carry ids and the drawn pairs only: never an event id, a role, a rules version or a registry version. A network
// error or a 5xx is retried with the same body after 1, 2 and 4 s; any other answer is final; nothing blocks the view.
import { BOUNDS } from './bounds';
import type { Reading } from './scene';
import type { Pair } from './spec';

export const EVENTS_PATH = '/api/learner/events';

/** The host's poster: `(path, body)`, built from `Services.http` in the app (its 401 hook applies). */
export type Post = (path: string, body: unknown) => Promise<Response>;

export interface ShownEvent { kind: 'diagram_shown'; session_id: string; cell_id: string; diagram_id: string }
export interface DrawnEvent {
  kind: 'diagram_drawn';
  session_id: string;
  cell_id: string;
  diagram_id: string;
  pairs: [string, string][];
  client: { unbound_arrows: number; undirected_arrows: number; free_texts: number };
}

export const shownEvent = (sessionId: string, cellId: string, diagramId: string): ShownEvent => ({
  kind: 'diagram_shown', session_id: sessionId, cell_id: cellId, diagram_id: diagramId,
});

const clamp = (n: number) => Math.max(0, Math.min(BOUNDS.scene_elements, Math.trunc(n)));
export const drawnEvent = (sessionId: string, cellId: string, diagramId: string, r: Reading): DrawnEvent => ({
  kind: 'diagram_drawn',
  session_id: sessionId,
  cell_id: cellId,
  diagram_id: diagramId,
  pairs: r.pairs.map((p: Pair) => [p[0], p[1]]),
  client: { unbound_arrows: clamp(r.unbound_arrows), undirected_arrows: clamp(r.undirected_arrows), free_texts: clamp(r.free_texts) },
});

export type Sleep = (ms: number) => Promise<void>;
const realSleep: Sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** Posts one event; resolves `true` when an answer other than a 5xx arrived, `false` after the retries. Never throws. */
export const postEvent = async (post: Post, event: ShownEvent | DrawnEvent, sleep: Sleep = realSleep): Promise<boolean> => {
  const body = { events: [event] };
  for (let attempt = 0; attempt <= BOUNDS.event_retries; attempt += 1) {
    if (attempt > 0) await sleep((BOUNDS.event_retry_delays_s[attempt - 1] ?? 4) * 1000);
    try {
      const res = await post(EVENTS_PATH, body);
      if (res.status < 500) return true;
    } catch {
      // A network error: retried.
    }
  }
  return false;
};

/** The harness's and a plain host's poster. */
export const fetchPost: Post = (path, body) =>
  fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), credentials: 'same-origin' });

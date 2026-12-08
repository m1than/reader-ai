// WEB-SESSION FR-SESSION-15: the post queue. A 503 or a network failure is retried with the same event body after 1, 2 and
// 4 s; after the third failure the post is "not sent" (the caller shows Not sent with a Retry). Queued posts live in
// memory only, and the page warns before unload while any post is unsent.

export const RETRY_DELAYS_S: readonly number[] = [1, 2, 4];

export interface SendResult {
  status: number;
  body?: unknown;
}

export type PostState = 'pending' | 'sent' | 'not_sent';

/** A queued event: its body (the id keys the post when present; a diagram event has none). */
export type QueuedEvent = { id?: string; kind?: string };

export interface PostQueue {
  /** Sends the event now and retries on 503 or a network failure; resolves with the final result. A post is keyed by
   * its event id; a diagram event (no id) gets a key of its own. */
  enqueue: (event: QueuedEvent) => Promise<SendResult>;
  /** Sends a not-sent event again, with the same body. */
  retry: (key: string) => Promise<SendResult> | null;
  state: (key: string) => PostState | undefined;
  /** Posts that are not sent yet (pending or not sent). */
  unsent: () => number;
  /** Resolves once every post enqueued so far has its final result (FR-SESSION-10: Close flushes before the end). */
  flush: () => Promise<void>;
  dispose: () => void;
}

const retryable = (status: number): boolean => status === 503 || status === 0;

export const createQueue = ({ send }: { send: (event: QueuedEvent) => Promise<SendResult> }): PostQueue => {
  const events = new Map<string, QueuedEvent>();
  const states = new Map<string, PostState>();

  const unsent = (): number => [...states.values()].filter((s) => s !== 'sent').length;

  const inflight = new Set<Promise<SendResult>>();

  const enqueue = (event: QueuedEvent): Promise<SendResult> => {
    const key = event.id ?? crypto.randomUUID();
    events.set(key, event);
    states.set(key, 'pending');
    const posted = new Promise<SendResult>((resolve) => {
      const attempt = (n: number): void => {
        void send(event).then((r) => {
          if (!retryable(r.status)) {
            states.set(key, 'sent');
            resolve(r);
            return;
          }
          const delay = RETRY_DELAYS_S[n];
          if (delay === undefined) {
            states.set(key, 'not_sent');
            resolve(r);
            return;
          }
          setTimeout(() => attempt(n + 1), delay * 1000);
        });
      };
      attempt(0);
    });
    inflight.add(posted);
    void posted.then(() => inflight.delete(posted));
    return posted;
  };

  const flush = async (): Promise<void> => {
    while (inflight.size > 0) await Promise.all([...inflight]);
  };

  const onBeforeUnload = (event: Event): void => {
    if (unsent() === 0) return;
    event.preventDefault();
    (event as BeforeUnloadEvent).returnValue = '';
  };
  window.addEventListener('beforeunload', onBeforeUnload);

  return {
    enqueue,
    retry: (key) => {
      const event = events.get(key);
      return event && states.get(key) === 'not_sent' ? enqueue(event) : null;
    },
    state: (key) => states.get(key),
    unsent,
    flush,
    dispose: () => window.removeEventListener('beforeunload', onBeforeUnload),
  };
};

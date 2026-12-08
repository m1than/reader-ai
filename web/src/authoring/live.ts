// The live wake-up of the review screens (WEB-AUTHORING FR-AUTHORING-10, -11): one EventSource on GET /api/events while
// a screen is mounted. A named event of a wake kind triggers a re-read; it never changes the shown state by itself
// (INV-AUTHORING-3), and its payload is never rendered, stored or logged (INV-AUTHORING-6). Every open, the first
// included, triggers a re-read; a CLOSED source reopens after 3000 ms doubling to 60000 ms, reset by the open event.
import { useEffect, useRef } from 'react';
import type { EventKind, ReaderEvent } from '../events/types';

/** The kinds B4 (V/wiring) registers for this screen; a typecheck proves each is a registered kind (assumption A2). */
export const WAKE_KINDS = ['pipeline.stage_done', 'pipeline.g1_waiting', 'pipeline.g2_waiting'] as const satisfies readonly EventKind[];

const BACKOFF_MIN_MS = 3000;
const BACKOFF_MAX_MS = 60000;
/** EventSource.CLOSED (WHATWG readyState 2), written out so a fake source needs no static member. */
const CLOSED = 2;

const isWakeEvent = (data: unknown): boolean => {
  if (typeof data !== 'string') return false;
  let parsed: unknown;
  try {
    parsed = JSON.parse(data);
  } catch {
    return false;
  }
  // The generated ReaderEvent's fields (FR-EVENTS-47); data without them is not an event and is ignored.
  const e = parsed as Partial<ReaderEvent> | null;
  return (
    typeof e === 'object' &&
    e !== null &&
    typeof e.id === 'number' &&
    typeof e.pos === 'number' &&
    typeof e.created_at === 'string' &&
    typeof e.kind === 'string' &&
    (WAKE_KINDS as readonly string[]).includes(e.kind)
  );
};

/** Calls `onWake` for every open of the stream and every named event of a wake kind, until unmount. */
export function useLiveWake(onWake: () => void): void {
  const wake = useRef(onWake);
  wake.current = onWake;

  useEffect(() => {
    if (typeof EventSource === 'undefined') return undefined;
    let source: EventSource | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let backoff = BACKOFF_MIN_MS;
    let stopped = false;

    const onKind = (event: Event) => {
      const data = (event as MessageEvent<unknown>).data;
      if (isWakeEvent(data)) wake.current();
    };

    const open = () => {
      if (stopped) return;
      source = new EventSource('/api/events');
      source.addEventListener('open', () => {
        backoff = BACKOFF_MIN_MS;
        wake.current();
      });
      for (const kind of WAKE_KINDS) source.addEventListener(kind, onKind);
      source.addEventListener('error', () => {
        if (source?.readyState !== CLOSED) return;
        source.close();
        timer = setTimeout(open, backoff);
        backoff = Math.min(backoff * 2, BACKOFF_MAX_MS);
      });
    };

    open();
    return () => {
      stopped = true;
      if (timer !== undefined) clearTimeout(timer);
      source?.close();
    };
  }, []);
}

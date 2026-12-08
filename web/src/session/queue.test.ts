// @trace FR-SESSION-15
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { errorText, ERROR_CODES } from './errors';
import { RETRY_DELAYS_S, createQueue } from './queue';

// Red: the queue of FR-SESSION-15. Retries reuse the event id; a third failure shows "Not sent" with a Retry control.
beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe('queue and errors (FR-SESSION-15)', () => {
  it('retries after 1, 2 and 4 s with the same event id, then reports Not sent', async () => {
    expect(RETRY_DELAYS_S).toEqual([1, 2, 4]);
    const bodies: (string | undefined)[] = [];
    // Green note 2026-12-08 (WEB-SESSION FR-SESSION-15, typing only): the queue's event shape.
    const send = vi.fn(async (body: { id?: string; kind?: string }) => {
      bodies.push(body.id);
      return { status: 503 };
    });
    const queue = createQueue({ send });
    const done = queue.enqueue({ id: 'e-1', kind: 'answer' });
    for (const s of [1, 2, 4]) await vi.advanceTimersByTimeAsync(s * 1000);
    await done;
    expect(bodies).toEqual(['e-1', 'e-1', 'e-1', 'e-1']);
    expect(queue.state('e-1')).toBe('not_sent');
  });

  it('warns before unload while any post is unsent', () => {
    const queue = createQueue({ send: async () => ({ status: 503 }) });
    queue.enqueue({ id: 'e-2', kind: 'answer' });
    const event = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(true);
  });

  it('every code of FR-SESSION-15 has a catalogue text, and an unknown code shows the generic one', () => {
    for (const code of ERROR_CODES) expect(errorText(code)).not.toBe(errorText('no_such_code'));
    expect(errorText('no_such_code')).toBe(errorText('__generic__'));
  });
});

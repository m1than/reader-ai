// @trace FR-AUTHORING-10 FR-AUTHORING-11 INV-AUTHORING-3 INV-AUTHORING-6
// The live wake-up hook (WEB-AUTHORING FR-AUTHORING-10, -11) against a fake EventSource that dispatches named events:
// a listed kind triggers one re-read; an unlisted kind and unparseable data trigger none; a CLOSED source reopens with
// the backoff 3000, 6000 … 60000 ms; every open, the first included, re-reads; no onmessage handler; closed on unmount.
import { act, render, renderHook } from '@testing-library/react';
import { createElement } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createAuthoringPort } from './api';
import { useLiveWake, WAKE_KINDS } from './live';
import { SectorsReview } from './sectors/SectorsReview';

class FakeEventSource extends EventTarget {
  static instances: FakeEventSource[] = [];
  readyState = 0;
  onmessage: unknown = null;
  closed = false;
  constructor(readonly url: string, readonly init?: unknown) {
    super();
    FakeEventSource.instances.push(this);
  }
  close() {
    this.closed = true;
    this.readyState = 2;
  }
  fire(type: string, data?: string) {
    this.dispatchEvent(type === 'open' || type === 'error' ? new Event(type) : new MessageEvent(type, { data }));
  }
}

const event = (kind: string) => JSON.stringify({ id: 1, pos: 1, kind, payload: {}, created_at: '2026-12-08T09:00:00Z' });
const current = () => FakeEventSource.instances[FakeEventSource.instances.length - 1]!;

beforeEach(() => {
  FakeEventSource.instances = [];
  vi.stubGlobal('EventSource', FakeEventSource);
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('named events (FR-AUTHORING-10)', () => {
  it('WAKE_KINDS is the three kinds B4 registers, and a listed kind triggers one re-read', () => {
    expect([...WAKE_KINDS]).toEqual(['pipeline.stage_done', 'pipeline.g1_waiting', 'pipeline.g2_waiting']);
    const onWake = vi.fn();
    renderHook(() => useLiveWake(onWake));
    current().fire('open');
    onWake.mockClear();
    current().fire('pipeline.stage_done', event('pipeline.stage_done'));
    expect(onWake).toHaveBeenCalledTimes(1);
  });

  it('an unlisted kind and unparseable data trigger no re-read and never throw', () => {
    const onWake = vi.fn();
    renderHook(() => useLiveWake(onWake));
    current().fire('open');
    onWake.mockClear();
    expect(() => current().fire('dev.ping', event('dev.ping'))).not.toThrow();
    expect(() => current().fire('pipeline.stage_done', '{not json')).not.toThrow();
    expect(() => current().fire('pipeline.g2_waiting', '{"kind":"pipeline.g2_waiting"}')).not.toThrow();
    expect(onWake).not.toHaveBeenCalled();
  });

  it('sets no onmessage handler and closes the source on unmount', () => {
    const { unmount } = renderHook(() => useLiveWake(vi.fn()));
    expect(current().onmessage).toBeNull();
    expect(current().url).toBe('/api/events');
    unmount();
    expect(current().closed).toBe(true);
  });
});

describe('reconnect (FR-AUTHORING-11)', () => {
  it('every open, the first included, re-reads the screen', () => {
    const onWake = vi.fn();
    renderHook(() => useLiveWake(onWake));
    current().fire('open');
    expect(onWake).toHaveBeenCalledTimes(1);
  });

  it('a CLOSED source reopens after 3000 ms, then 6000, capped at 60000, and a fresh open resets the backoff', () => {
    const onWake = vi.fn();
    renderHook(() => useLiveWake(onWake));
    const gaps: number[] = [];
    let last = FakeEventSource.instances.length;
    const closeAndWait = (): number => {
      current().readyState = 2;
      current().fire('error');
      let waited = 0;
      while (FakeEventSource.instances.length === last && waited < 120_000) {
        vi.advanceTimersByTime(500);
        waited += 500;
      }
      last = FakeEventSource.instances.length;
      return waited;
    };
    for (let i = 0; i < 7; i += 1) gaps.push(closeAndWait());
    expect(gaps).toEqual([3000, 6000, 12000, 24000, 48000, 60000, 60000]);

    current().fire('open');
    current().readyState = 2;
    current().fire('error');
    expect(closeAndWait()).toBe(3000);
  });

  it('sends no Last-Event-ID: the source is created from the URL alone', () => {
    renderHook(() => useLiveWake(vi.fn()));
    expect(current().init).toBeUndefined();
  });

  it('leaves a 401 to the shell: a route read that answers 401 calls onUnauthorized once, opens no source and closes none', async () => {
    const onUnauthorized = vi.fn();
    const fetchFn = vi.fn(async () => new Response(null, { status: 401 }));
    const port = createAuthoringPort({ fetch: fetchFn as unknown as typeof fetch, onUnauthorized });
    render(createElement(SectorsReview, { courseId: 'c-fixture', port }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(fetchFn).toHaveBeenCalledTimes(1);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    expect(FakeEventSource.instances).toHaveLength(1);
    expect(current().closed).toBe(false);
  });
});

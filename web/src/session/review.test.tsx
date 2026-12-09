// @trace FR-SESSION-8
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../app/api';
import { createPoster, type LearnerEvent } from './events';
import { withRenewal } from './renew';
import { ReviewRoute, startReview } from './Review';
import { renewSession } from './session';

// Red: review routes (FR-SESSION-8). The served list renders in order from each item's own revision; the route view takes over the home's session.
const ROUTE = '0d'.repeat(32);
// The revision of the served items (the served row carries no type; the item's type is in its revision): q1 a number,
// q2 a choice (its options as the notebook holds them), g1 a graph in its own cell.
const REVISION = {
  cells: [
    { id: 'check-a1', metadata: { reader: { kind: 'check', items: [
      { id: 'q1', text: 'How many?', answer: { type: 'number', value: 3 } },
      { id: 'q2', text: 'Which property?', answer: { type: 'choice', options: ['Safety', 'Liveness', 'Throughput'], correct: 0 } },
    ] } } },
    { id: 'graph-a1', metadata: { reader: { kind: 'check', items: [{ id: 'g1', text: 'Pair them', answer: { type: 'graph' } }] } } },
  ],
};
const served = (cellId: string, itemId: string, serveId: string) => ({
  serve_id: serveId, lesson_id: 'a1000000-0000-4000-8000-000000000001', revision_sha256: 'a1'.repeat(32), cell_id: cellId, item_id: itemId, served_as: 'review',
});

afterEach(cleanup);

describe('review routes (FR-SESSION-8)', () => {
  it('renders the served items in order, each from its own revision, with its serve_id on the answer', async () => {
    // Green note 2026-12-08 (WEB-SESSION FR-SESSION-8): the route is listed, Start opens the session, the item loads from its revision.
    const api = {
      routes: vi.fn(async () => ({ routes: [{ id: ROUTE, action: 'review', concepts: ['quorum'], items: [], minutes: 1, optional: false, statement_id: 's', offered_from: '2026-12-08' }] })),
      openSession: vi.fn(async () => ({ session_id: 's1', served: [served('check-a1', 'q2', 'v2')], revision_sha256: 'a1'.repeat(32) })),
      postEvent: vi.fn(async () => ({ status: 'inserted', outcome: 'correct' })),
      revision: vi.fn(async () => REVISION),
    };
    render(<ReviewRoute routeId={ROUTE} api={api as never} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Start review' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Safety' }));
    await waitFor(() => expect(api.postEvent).toHaveBeenCalledWith(expect.objectContaining({ kind: 'answer', serve_id: 'v2', item_id: 'q2' })));
  });

  it('the home Start renders item 1 in place with its number field focused', async () => {
    const api = { openSession: vi.fn(async () => ({ session_id: 's1', served: [served('check-a1', 'q1', 'v1')] })), revision: vi.fn(async () => REVISION) };
    const { container } = render(await startReview({ routeId: ROUTE, api: api as never, inPlace: true }));
    expect(container.querySelector('input[type="number"]')).toBe(document.activeElement);
  });

  it('a graph first item navigates to the route view instead of rendering on the home', async () => {
    const navigate = vi.fn();
    const api = { openSession: vi.fn(async () => ({ session_id: 's1', served: [served('graph-a1', 'g1', 'v9')] })), revision: vi.fn(async () => REVISION) };
    await startReview({ routeId: ROUTE, api: api as never, inPlace: true, navigate });
    expect(navigate).toHaveBeenCalledWith(`/review/${ROUTE}`);
  });

  it('the route view takes over the home session: no end, no second open, answered items not shown again', async () => {
    // Green note 2026-12-08 (WEB-SESSION FR-SESSION-8): the option comes from the item's revision, which loads after the render.
    const api = { openSession: vi.fn(), endSession: vi.fn(), revision: vi.fn(async () => REVISION) };
    render(<ReviewRoute routeId={ROUTE} api={api as never} takeOver={{ session_id: 's1', answered: ['v1'], served: [served('check-a1', 'q1', 'v1'), served('check-a1', 'q2', 'v2')] }} />);
    expect(api.openSession).not.toHaveBeenCalled();
    expect(api.endSession).not.toHaveBeenCalled();
    expect(screen.queryByRole('spinbutton')).toBeNull();
    expect(await screen.findByRole('button', { name: 'Safety' })).toBeTruthy();
  });

  it('a route no longer listed shows the done state without a count', async () => {
    render(<ReviewRoute routeId={ROUTE} api={{ routes: async () => ({ routes: [] }) } as never} />);
    expect(await screen.findByText(/done/i)).toBeTruthy();
  });

  it('leaving the route view ends the session it holds, with keepalive', async () => {
    const api = { openSession: vi.fn(), endSession: vi.fn(async () => ({})), revision: vi.fn(async () => REVISION) };
    const { unmount } = render(<ReviewRoute routeId={ROUTE} api={api as never} takeOver={{ session_id: 's1', answered: [], served: [served('check-a1', 'q2', 'v2')] }} />);
    unmount();
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('s1', { keepalive: true }));
  });

  it('leaving while Start is still opening ends the session once it opens', async () => {
    let resolveOpen: (value: unknown) => void = () => undefined;
    const api = {
      routes: vi.fn(async () => ({ routes: [{ id: ROUTE, action: 'review', concepts: [], items: [], minutes: 1, optional: false, statement_id: 's', offered_from: '2026-12-08' }] })),
      openSession: vi.fn(() => new Promise((resolve) => (resolveOpen = resolve))),
      endSession: vi.fn(async () => ({})),
      postEvent: vi.fn(),
    };
    const { unmount } = render(<ReviewRoute routeId={ROUTE} api={api as never} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Start review' }));
    unmount();
    resolveOpen({ session_id: 's2', served: [served('check-a1', 'q2', 'v2')] });
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('s2', { keepalive: true }));
  });

  it('answering the last served item ends the session', async () => {
    const api = { openSession: vi.fn(), endSession: vi.fn(async () => ({})), postEvent: vi.fn(async () => ({ status: 'inserted', outcome: 'correct' })), revision: vi.fn(async () => REVISION) };
    render(<ReviewRoute routeId={ROUTE} api={api as never} takeOver={{ session_id: 's3', answered: ['v2'], served: [served('check-a1', 'q2', 'v2')] }} />);
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('s3'));
  });

  it('Decline shows the decline session served checks, and Not now ends that session', async () => {
    const api = {
      routes: vi.fn(async () => ({ routes: [{ id: ROUTE, action: 'review', concepts: [], items: [{ lesson_id: 'a1000000-0000-4000-8000-000000000001' }], minutes: 1, optional: true, statement_id: 's', offered_from: '2026-12-08' }] })),
      openSession: vi.fn(async () => ({ session_id: 's9', served: [{ ...served('check-a1', 'q2', 'v9'), served_as: 'dispute' }] })),
      endSession: vi.fn(async () => ({})),
      postEvent: vi.fn(async () => ({ status: 'inserted' })),
      revision: vi.fn(async () => REVISION),
    };
    render(<ReviewRoute routeId={ROUTE} api={api as never} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Not for today' }));
    await waitFor(() => expect(api.postEvent).toHaveBeenCalledWith(expect.objectContaining({ kind: 'decline', session_id: 's9' })));
    fireEvent.click(await screen.findByRole('button', { name: 'Not now' }));
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('s9'));
    expect(await screen.findByText(/done/i)).toBeTruthy();
  });

  // FR-SESSION-3: the route view's session is renewed like a lesson session's, with the same one-renewal bound.
  it('a post refused session_ended opens one new session for the route, ends the new one on leaving, and renews no further', async () => {
    const routeRow = { id: ROUTE, action: 'review', concepts: [], items: [], minutes: 1, optional: false, statement_id: 's', offered_from: '2026-12-08' };
    const bodies = [
      { session_id: 's1', served: [served('check-a1', 'q2', 'v2')] },
      { session_id: 's2', served: [served('check-a1', 'q2', 'v2b')] },
    ];
    const sent: { session_id: string; serve_id?: unknown }[] = [];
    const backend = createPoster({
      api: {
        postEvents: async ({ events }) => {
          sent.push(events[0] as { session_id: string });
          // Every post is refused session_ended: the ended session's, and the renewed session's too.
          return { status: 200, body: { results: [{ id: null, status: 'refused', code: 'session_ended' }] } };
        },
      },
    });
    const postEvent = withRenewal(backend, renewSession).post;
    const api = {
      routes: vi.fn(async () => ({ routes: [routeRow] })),
      openSession: vi.fn(async () => bodies.shift()),
      endSession: vi.fn(async () => ({})),
      postEvent: vi.fn((event: LearnerEvent) => postEvent(event) as never),
      revision: vi.fn(async () => REVISION),
    };
    const { unmount } = render(<ReviewRoute routeId={ROUTE} api={api as never} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Start review' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Safety' }));
    await waitFor(() => expect(api.openSession).toHaveBeenCalledTimes(2));
    expect(api.openSession).toHaveBeenLastCalledWith(expect.objectContaining({ route_id: ROUTE }));
    // a later post of the learner's own goes into the new session, with its serve id, and is refused again: no third open
    await postEvent({ kind: 'answer', id: 'act-1', session_id: 's1', cell_id: 'check-a1', item_id: 'q2', serve_id: 'v2', response: 0 });
    expect(sent.at(-1)).toMatchObject({ session_id: 's2', serve_id: 'v2b' });
    expect(api.openSession).toHaveBeenCalledTimes(2);
    unmount();
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('s2', { keepalive: true }));
    expect(api.endSession).not.toHaveBeenCalledWith('s1', expect.anything());
  });

  it('a post refused session_ended in the decline session opens one new lesson session without a second decline, and leaving ends it', async () => {
    const lesson = 'a1000000-0000-4000-8000-000000000001';
    const bodies = [
      { session_id: 'd1', served: [{ ...served('check-a1', 'q2', 'v9'), served_as: 'dispute' }] },
      { session_id: 'd2', served: [] },
    ];
    // the decline is accepted; every later post of the session is refused session_ended
    const backend = createPoster({
      api: {
        postEvents: async ({ events }) => ({
          status: 200,
          body: { results: [events[0]?.kind === 'decline' ? { id: null, status: 'inserted' } : { id: null, status: 'refused', code: 'session_ended' }] },
        }),
      },
    });
    const postEvent = withRenewal(backend, renewSession).post;
    const posted: LearnerEvent[] = [];
    const api = {
      routes: vi.fn(async () => ({ routes: [{ id: ROUTE, action: 'review', concepts: [], items: [{ lesson_id: lesson }], minutes: 1, optional: true, statement_id: 's', offered_from: '2026-12-08' }] })),
      openSession: vi.fn(async () => bodies.shift()),
      endSession: vi.fn(async () => ({})),
      postEvent: vi.fn((event: LearnerEvent) => {
        posted.push(event);
        return postEvent(event) as never;
      }),
      revision: vi.fn(async () => REVISION),
    };
    const { unmount } = render(<ReviewRoute routeId={ROUTE} api={api as never} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Not for today' }));
    await waitFor(() => expect(api.postEvent).toHaveBeenCalledWith(expect.objectContaining({ kind: 'decline', session_id: 'd1' })));
    await screen.findByRole('button', { name: 'Not now' });
    // a later post of the decline session is refused session_ended: the session is renewed, and the decline is not posted again
    await postEvent({ kind: 'answer', id: 'act-1', session_id: 'd1', cell_id: 'check-a1', item_id: 'q2', response: 0 });
    expect(api.openSession).toHaveBeenCalledTimes(2);
    expect(api.openSession).toHaveBeenLastCalledWith(expect.objectContaining({ lesson_id: lesson }));
    expect(posted.filter((e) => e.kind === 'decline')).toHaveLength(1);
    unmount();
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('d2', { keepalive: true }));
  });

  it('a refused open shows the refusal text and enables Start again', async () => {
    const api = {
      routes: vi.fn(async () => ({ routes: [{ id: ROUTE, action: 'review', concepts: ['quorum'], items: [], minutes: 1, optional: false, statement_id: 's', offered_from: '2026-12-08' }] })),
      openSession: vi.fn(async () => {
        throw new ApiError(409, 'session_full');
      }),
      postEvent: vi.fn(),
      revision: vi.fn(async () => REVISION),
    };
    render(<ReviewRoute routeId={ROUTE} api={api as never} />);
    const start = await screen.findByRole('button', { name: 'Start review' });
    fireEvent.click(start);
    expect(await screen.findByText('This session has too many actions. Close it and start a new one.')).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Start review' }) as HTMLButtonElement).disabled).toBe(false);
  });
});

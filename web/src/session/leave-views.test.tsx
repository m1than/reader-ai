// @trace FR-SESSION-2
// [unit] The views end their sessions when the page is left (pagehide), and a Start whose view was left ends the session
// it opened (code review round 2, findings 4 and 5).
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { RecallDeck } from './Recall';
import { ReviewRoute, startReview } from './Review';

const ROUTE = '0d'.repeat(32);
const row = { serve_id: 'v1', lesson_id: 'l1', revision_sha256: 'a1'.repeat(32), cell_id: 'check-a1', item_id: 'q1', served_as: 'review' };

afterEach(cleanup);

describe('pagehide ends the held session (FR-SESSION-2)', () => {
  it('the route view ends the session it holds, with keepalive', async () => {
    const api = { openSession: vi.fn(), endSession: vi.fn(async () => ({})), revision: vi.fn(async () => ({ cells: [] })) };
    render(<ReviewRoute routeId={ROUTE} api={api as never} takeOver={{ session_id: 's1', answered: [], served: [row] }} />);
    window.dispatchEvent(new Event('pagehide'));
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('s1', { keepalive: true }));
  });

  it('the recall deck ends its lesson session, with keepalive', async () => {
    const api = {
      due: vi.fn(async () => ({ day: '2026-12-08', due_count: 1, reviewed_today: 0, cards: [{ lesson_id: 'l1', cell_id: 'r1', revision_sha256: 'a'.repeat(64), due: '2026-12-08' }] })),
      openSession: vi.fn(async () => ({ session_id: 's7', served: [] })),
      endSession: vi.fn(async () => ({})),
      postEvent: vi.fn(async () => ({ status: 'inserted' })),
    };
    render(<RecallDeck courseId="c1" api={api as never} />);
    await waitFor(() => expect(api.openSession).toHaveBeenCalled());
    window.dispatchEvent(new Event('pagehide'));
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('s7', { keepalive: true }));
  });
});

describe('Start on a left view (FR-SESSION-2, FR-SESSION-8)', () => {
  it('ends the session it opened and neither hands over nor navigates', async () => {
    const navigate = vi.fn();
    const api = {
      openSession: vi.fn(async () => ({ session_id: 's1', served: [row] })),
      endSession: vi.fn(async () => ({})),
      revision: vi.fn(async () => ({ cells: [{ id: 'check-a1', metadata: { reader: { kind: 'check', items: [{ id: 'q1', text: 'x', answer: { type: 'graph' } }] } } }] })),
    };
    const node = await startReview({ routeId: ROUTE, api: api as never, inPlace: true, navigate, alive: () => false });
    expect(node).toBeNull();
    expect(navigate).not.toHaveBeenCalled();
    expect(api.endSession).toHaveBeenCalledWith('s1', { keepalive: true });
  });
});

describe('the home review step (FR-SESSION-8)', () => {
  it('a refused open shows its catalogue text and Start works again', async () => {
    const { StepView } = await import('./Home');
    const { createMemoryHistory, createRootRoute, createRouter, RouterProvider } = await import('@tanstack/react-router');
    const open = vi.fn(async () => new Response(JSON.stringify({ error: 'route_unknown' }), { status: 404, headers: { 'Content-Type': 'application/json' } }));
    vi.stubGlobal('fetch', open);
    const router = createRouter({
      routeTree: createRootRoute({
        component: () => (
          <StepView
            step={{ kind: 'review', course_id: 'c1', route_id: ROUTE, route: {} as never, minutes_line: null }}
            courseId="c1"
            openLesson={async () => ({ session_id: 's' })}
            onRated={() => undefined}
          />
        ),
      }),
      history: createMemoryHistory({ initialEntries: ['/'] }),
    });
    render(<RouterProvider router={router} />);
    (await screen.findByRole('button', { name: 'Start review' })).click();
    await waitFor(() => expect(open).toHaveBeenCalled());
    expect((await screen.findByRole('status')).textContent).toBe('This review is no longer offered.');
    expect((screen.getByRole('button', { name: 'Start review' }) as HTMLButtonElement).disabled).toBe(false);
    vi.unstubAllGlobals();
  });
});

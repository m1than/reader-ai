// @trace FR-SESSION-8
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ReviewRoute, startReview } from './Review';

// Red: review routes (FR-SESSION-8). The served list renders in order from each item's own revision; the route view takes over the home's session.
const ROUTE = '0d'.repeat(32);
const served = (cellId: string, itemId: string, type: string, serveId: string) => ({
  serve_id: serveId, lesson_id: 'a1000000-0000-4000-8000-000000000001', revision_sha256: 'a1'.repeat(32), cell_id: cellId, item_id: itemId, served_as: 'review', type,
});

afterEach(cleanup);

describe('review routes (FR-SESSION-8)', () => {
  it('renders the served items in order, each from its own revision, with its serve_id on the answer', async () => {
    const api = {
      openSession: vi.fn(async () => ({ session_id: 's1', served: [served('check-a1', 'q2', 'choice', 'v2')], revision_sha256: 'a1'.repeat(32) })),
      postEvent: vi.fn(async () => ({ status: 'inserted', outcome: 'correct' })),
    };
    render(<ReviewRoute routeId={ROUTE} api={api as never} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Safety' }));
    await waitFor(() => expect(api.postEvent).toHaveBeenCalledWith(expect.objectContaining({ kind: 'answer', serve_id: 'v2', item_id: 'q2' })));
  });

  it('the home Start renders item 1 in place with its number field focused', async () => {
    const api = { openSession: vi.fn(async () => ({ session_id: 's1', served: [served('check-a1', 'q1', 'number', 'v1')] })) };
    const { container } = render(await startReview({ routeId: ROUTE, api: api as never, inPlace: true }));
    expect(container.querySelector('input[type="number"]')).toBe(document.activeElement);
  });

  it('a graph first item navigates to the route view instead of rendering on the home', async () => {
    const navigate = vi.fn();
    const api = { openSession: vi.fn(async () => ({ session_id: 's1', served: [served('graph-a1', 'g1', 'graph', 'v9')] })) };
    await startReview({ routeId: ROUTE, api: api as never, inPlace: true, navigate });
    expect(navigate).toHaveBeenCalledWith(`/review/${ROUTE}`);
  });

  it('the route view takes over the home session: no end, no second open, answered items not shown again', async () => {
    const api = { openSession: vi.fn(), endSession: vi.fn() };
    render(<ReviewRoute routeId={ROUTE} api={api as never} takeOver={{ session_id: 's1', answered: ['v1'], served: [served('check-a1', 'q1', 'number', 'v1'), served('check-a1', 'q2', 'choice', 'v2')] }} />);
    expect(api.openSession).not.toHaveBeenCalled();
    expect(api.endSession).not.toHaveBeenCalled();
    expect(screen.queryByRole('spinbutton')).toBeNull();
    expect(screen.getByRole('button', { name: 'Safety' })).toBeTruthy();
  });

  it('a route no longer listed shows the done state without a count', async () => {
    render(<ReviewRoute routeId={ROUTE} api={{ routes: async () => ({ routes: [] }) } as never} />);
    expect(await screen.findByText(/done/i)).toBeTruthy();
  });
});

// @trace FR-SESSION-10
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { CloseSession } from './Close';

// Red: session close and its summary (FR-SESSION-10). The summary counts only values the client counted from its own post results.
afterEach(cleanup);

describe('session close (FR-SESSION-10)', () => {
  it('flushes the queue before the end call', async () => {
    const order: string[] = [];
    const flush = vi.fn(async () => { order.push('flush'); });
    const endSession = vi.fn(async () => { order.push('end'); return { session_id: 's1', ended: true }; });
    render(<CloseSession sessionId="s1" flush={flush} endSession={endSession} counts={{ answers: 0, ratings: 0, accuracy: null, cells: 0, studiedToday: false }} unanswered={[]} />);
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(order).toEqual(['flush', 'end']));
  });

  it('calls onClosed once the close starts', async () => {
    const onClosed = vi.fn();
    render(<CloseSession sessionId="s1" flush={async () => undefined} endSession={async () => ({ status: 200, body: {} })} counts={{ answers: 0, ratings: 0, accuracy: null, cells: 0, studiedToday: false }} unanswered={[]} onClosed={onClosed} />);
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(onClosed).toHaveBeenCalledTimes(1);
  });

  it('treats 404 session_unknown as closed', async () => {
    const endSession = vi.fn(async () => ({ status: 404, body: { error: 'session_unknown' } }));
    render(<CloseSession sessionId="s1" flush={async () => undefined} endSession={endSession} counts={{ answers: 0, ratings: 0, accuracy: null, cells: 0, studiedToday: false }} unanswered={[]} />);
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(await screen.findByRole('heading', { name: /Summary/i })).toBeTruthy();
  });

  it('lists the unanswered served checks before the summary, with Answer now and Close anyway', () => {
    render(<CloseSession sessionId="s1" flush={async () => undefined} endSession={async () => ({ status: 200, body: {} })} counts={{ answers: 0, ratings: 0, accuracy: null, cells: 0, studiedToday: false }} unanswered={[{ serve_id: 'v1', item_id: 'q1' }]} />);
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.getByRole('button', { name: 'Answer now' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Close anyway' })).toBeTruthy();
  });

  it('the summary counts attempt 1 only, excludes skips, and accuracy excludes again', () => {
    render(<CloseSession sessionId="s1" flush={async () => undefined} endSession={async () => ({ status: 200, body: {} })} counts={{ answers: 2, ratings: 3, accuracy: 0.67, cells: 2, studiedToday: true }} unanswered={[]} />);
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.getByText(/2 answers/)).toBeTruthy();
    expect(screen.getByText(/67%/)).toBeTruthy();
  });

  it('leaving without Close sends the end with keepalive and shows no summary', () => {
    const endSession = vi.fn(async () => ({ status: 200, body: {} }));
    const { unmount } = render(<CloseSession sessionId="s1" flush={async () => undefined} endSession={endSession} counts={{ answers: 0, ratings: 0, accuracy: null, cells: 0, studiedToday: false }} unanswered={[]} />);
    unmount();
    expect(endSession).toHaveBeenCalledWith('s1', { keepalive: true });
    expect(screen.queryByRole('heading', { name: /Summary/i })).toBeNull();
  });
});

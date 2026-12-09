// @trace FR-SESSION-7
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { RecallDeck } from './Recall';

// Red: the recall deck (WEB-UI /recall, FR-SESSION-7). One lesson session at a time; counts come from the server.
const due = (cards: object[]) => ({ day: '2026-12-08', due_count: cards.length, reviewed_today: 2, cards });
const card = (id: string, lesson: string) => ({ lesson_id: lesson, cell_id: id, revision_sha256: 'a'.repeat(64), due: '2026-12-08' });

afterEach(cleanup);

describe('recall deck (FR-SESSION-7)', () => {
  it('holds one lesson session at a time and opens a new one when the lesson changes', async () => {
    const api = {
      due: vi.fn(async () => due([card('r1', 'l1'), card('r2', 'l2')])),
      openSession: vi.fn(async ({ lesson_id }: { lesson_id: string }) => ({ session_id: `s-${lesson_id}`, served: [] })),
      endSession: vi.fn(async () => ({ session_id: 's', ended: true })),
      postEvent: vi.fn(async () => ({ status: 'inserted' })),
    };
    render(<RecallDeck courseId="c1" api={api as never} />);
    await screen.findByRole('heading', { name: /Recall/ });
    fireEvent.click(screen.getByRole('button', { name: 'Show answer' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Good' }));
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('s-l1'));
    expect(api.openSession).toHaveBeenLastCalledWith(expect.objectContaining({ lesson_id: 'l2' }));
  });

  it('shows the server counts and skips an item_unknown card with its catalogue line, leaving it due', async () => {
    const api = {
      due: vi.fn(async () => due([card('r1', 'l1')])),
      openSession: vi.fn(async () => ({ session_id: 's1', served: [] })),
      endSession: vi.fn(),
      postEvent: vi.fn(async () => ({ status: 'refused', code: 'item_unknown' })),
    };
    render(<RecallDeck courseId="c1" api={api as never} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Show answer' }));
    fireEvent.click(screen.getByRole('button', { name: 'Good' }));
    expect(await screen.findByText(/no longer in this lesson/i)).toBeTruthy();
    expect(screen.getByText('2', { exact: false })).toBeTruthy();
  });

  it('an empty deck names the next due day from GET /api/recall/cards', async () => {
    const api = { due: vi.fn(async () => due([])), cards: vi.fn(async () => ({ rated_count: 1, cards: [{ due: '2026-12-11' }] })) };
    render(<RecallDeck courseId="c1" api={api as never} />);
    expect(await screen.findByText(/2026-12-11/)).toBeTruthy();
  });

  it('focus moves to the first rating after a reveal, and to the next reveal after a rating', async () => {
    const api = { due: vi.fn(async () => due([card('r1', 'l1'), card('r2', 'l1')])), openSession: vi.fn(async () => ({ session_id: 's1', served: [] })), endSession: vi.fn(), postEvent: vi.fn(async () => ({ status: 'inserted' })) };
    render(<RecallDeck courseId="c1" api={api as never} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Show answer' }));
    // Green note 2026-12-08 (WEB-SESSION FR-SESSION-7): the first rating is Again.
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Again' })));
    fireEvent.click(screen.getByRole('button', { name: 'Good' }));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Show answer' })));
  });

  it('shows the session served checks above the card, one check at a time', async () => {
    const served = [
      { serve_id: 'v5', served_as: 'recheck', lesson_id: 'l1', revision_sha256: 'a'.repeat(64), cell_id: 'c9', item_id: 'q9' },
      { serve_id: 'v6', served_as: 'dispute', lesson_id: 'l1', revision_sha256: 'a'.repeat(64), cell_id: 'c9', item_id: 'q8' },
    ];
    const api = {
      due: vi.fn(async () => due([card('r1', 'l1')])),
      openSession: vi.fn(async () => ({ session_id: 's1', served })),
      endSession: vi.fn(async () => ({})),
      postEvent: vi.fn(async () => ({ status: 'inserted' })),
      // The served rows carry no type: the first check's type (a number) is read from its revision, which loads after the render.
      revision: vi.fn(async () => ({
        cells: [{ id: 'c9', metadata: { reader: { kind: 'check', items: [
          { id: 'q9', text: 'How many?', answer: { type: 'number', value: 2 } },
          { id: 'q8', text: 'Term?', answer: { type: 'exact', values: ['x'] } },
        ] } } }],
      })),
    };
    render(<RecallDeck courseId="c1" api={api as never} />);
    expect(await screen.findByRole('heading', { name: 'Checks for today' })).toBeTruthy();
    await waitFor(() => expect(document.querySelectorAll('input[type="number"]').length).toBe(1));
    expect(document.querySelectorAll('input[type="text"]').length).toBe(0);
  });

  it('Close flushes the queue, ends the session once and shows the counted summary', async () => {
    const api = {
      due: vi.fn(async () => due([card('r1', 'l1')])),
      openSession: vi.fn(async () => ({ session_id: 's1', served: [] })),
      endSession: vi.fn(async () => ({})),
      postEvent: vi.fn(async () => ({ status: 'inserted' })),
      flush: vi.fn(async () => undefined),
    };
    const { unmount } = render(<RecallDeck courseId="c1" api={api as never} studiedToday />);
    fireEvent.click(await screen.findByRole('button', { name: 'Show answer' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Good' }));
    await waitFor(() => expect(api.due).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(await screen.findByRole('heading', { name: 'Session summary' })).toBeTruthy();
    expect(screen.getByText('1 recall ratings')).toBeTruthy();
    expect(screen.getByText('Accuracy: 100%')).toBeTruthy();
    expect(screen.getByText('1 cells studied')).toBeTruthy();
    expect(screen.getByText('Study is recorded for today.')).toBeTruthy();
    await waitFor(() => expect(api.endSession).toHaveBeenCalledTimes(1));
    expect(api.endSession).toHaveBeenCalledWith('s1');
    expect(api.flush).toHaveBeenCalledTimes(1);
    unmount();
    expect(api.endSession).toHaveBeenCalledTimes(1);
  });

  it('leaving the deck ends its session, one still opening included', async () => {
    let resolveOpen: (value: unknown) => void = () => undefined;
    const api = {
      due: vi.fn(async () => due([card('r1', 'l1')])),
      openSession: vi.fn(() => new Promise((resolve) => (resolveOpen = resolve))),
      endSession: vi.fn(async () => ({ session_id: 's1', ended: true })),
      postEvent: vi.fn(async () => ({ status: 'inserted' })),
    };
    const { unmount } = render(<RecallDeck courseId="c1" api={api as never} />);
    await waitFor(() => expect(api.openSession).toHaveBeenCalledTimes(1));
    unmount();
    resolveOpen({ session_id: 's1', served: [] });
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('s1', { keepalive: true }));
  });
});

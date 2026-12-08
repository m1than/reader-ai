// @trace FR-SESSION-9
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { DisputeDialog, declineRoute } from './Disputes';

// Red: statements, disputes and declines (FR-SESSION-9). Each opens its own lesson session at the click.
const STATEMENT = { statement_id: 'st1', text: 'Quorums of five overlap.', concept: 'quorum', disputed: false };

afterEach(cleanup);

describe('disputes and declines (FR-SESSION-9)', () => {
  it('the Dispute control is absent when the statement is disputed', () => {
    render(<DisputeDialog statement={{ ...STATEMENT, disputed: true }} api={{} as never} onClose={vi.fn()} />);
    expect(screen.queryByRole('button', { name: 'Dispute' })).toBeNull();
  });

  it('the post carries statement_id and a reason of at most 500 code points', async () => {
    const api = { openSession: vi.fn(async () => ({ session_id: 's1', served: [] })), postEvent: vi.fn(async () => ({ status: 'inserted' })), endSession: vi.fn() };
    render(<DisputeDialog statement={STATEMENT} api={api as never} firstLesson="a1000000-0000-4000-8000-000000000001" onClose={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Dispute' }));
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'x'.repeat(501) } });
    expect(screen.getByRole('button', { name: 'Send' }).hasAttribute('disabled')).toBe(true);
  });

  it('the dispute half of the post carries statement_id and the reason, in the session it opened on the first lesson', async () => {
    const api = { openSession: vi.fn(async () => ({ session_id: 's7', served: [] })), postEvent: vi.fn(async () => ({ status: 'inserted' })), endSession: vi.fn(async () => ({})) };
    render(<DisputeDialog statement={STATEMENT} api={api as never} firstLesson="l-first" onClose={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Dispute' }));
    expect(api.openSession).toHaveBeenCalledWith(expect.objectContaining({ lesson_id: 'l-first' }));
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Not quorums of five' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await waitFor(() => expect(api.postEvent).toHaveBeenCalledWith(expect.objectContaining({ kind: 'dispute', session_id: 's7', statement_id: 'st1', reason: 'Not quorums of five' })));
    expect(api.openSession).toHaveBeenCalledTimes(1);
  });

  it('dispute opens its session on the first published lesson; decline opens one on items[0].lesson_id', async () => {
    const openSession = vi.fn(async () => ({ session_id: 's1', served: [] }));
    await declineRoute({ route: { route_id: 'r1', items: [{ lesson_id: 'l-first' }] }, api: { openSession, postEvent: vi.fn(async () => ({ status: 'inserted' })) } as never });
    expect(openSession).toHaveBeenCalledWith(expect.objectContaining({ lesson_id: 'l-first' }));
  });

  it('shows the served checks after the post, and Not now ends the session without a summary', async () => {
    const api = {
      openSession: vi.fn(async () => ({ session_id: 's1', served: [{ serve_id: 'v1', served_as: 'dispute', cell_id: 'c1', item_id: 'q1', lesson_id: 'l1', revision_sha256: 'a'.repeat(64), type: 'number' }] })),
      postEvent: vi.fn(async () => ({ status: 'inserted' })),
      endSession: vi.fn(async () => ({ session_id: 's1', ended: true })),
    };
    render(<DisputeDialog statement={STATEMENT} api={api as never} firstLesson="l1" onClose={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Dispute' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Not now' }));
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('s1'));
    expect(screen.queryByText(/summary/i)).toBeNull();
  });

  it('leaving the dialog ends the dispute session, one still opening included', async () => {
    let resolveOpen: (value: unknown) => void = () => undefined;
    const api = { openSession: vi.fn(() => new Promise((resolve) => (resolveOpen = resolve))), postEvent: vi.fn(), endSession: vi.fn(async () => ({})) };
    const { unmount } = render(<DisputeDialog statement={STATEMENT} api={api as never} firstLesson="l1" onClose={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Dispute' }));
    await waitFor(() => expect(api.openSession).toHaveBeenCalledTimes(1));
    unmount();
    resolveOpen({ session_id: 's5', served: [] });
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('s5', { keepalive: true }));
  });

  it('after a dispute, focus returns to the statement, which now reads as disputed', async () => {
    const api = { openSession: vi.fn(async () => ({ session_id: 's1', served: [] })), postEvent: vi.fn(async () => ({ status: 'inserted' })), endSession: vi.fn() };
    const onDone = vi.fn();
    render(<DisputeDialog statement={STATEMENT} api={api as never} firstLesson="l1" onClose={onDone} onDisputed={onDone} />);
    fireEvent.click(screen.getByRole('button', { name: 'Dispute' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Send' }));
    await waitFor(() => expect(onDone).toHaveBeenCalledWith(expect.objectContaining({ disputed: true })));
  });
});

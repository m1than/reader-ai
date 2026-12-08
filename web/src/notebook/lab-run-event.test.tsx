// @trace FR-NOTEBOOK-5 FR-NOTEBOOK-16
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { LabCell } from './LabCell';

// Red: each Run of a lab cell in a lesson session posts lab_run; the execute request is never held back by the post (FR-NOTEBOOK-16).
afterEach(cleanup);

const cell = { cell_id: 'lab-a1', kind: 'lab', source: 'print(1)' };

describe('lab run event (FR-NOTEBOOK-16, FR-NOTEBOOK-5)', () => {
  it('a Run posts lab_run with the cell id once', () => {
    const post = vi.fn(async () => ({ status: 'inserted' }));
    const execute = vi.fn();
    render(<LabCell cell={cell} session={{ session_id: 's1' }} postEvent={post} execute={execute} />);
    fireEvent.click(screen.getByRole('button', { name: 'Run' }));
    expect(post).toHaveBeenCalledTimes(1);
    expect(post).toHaveBeenCalledWith(expect.objectContaining({ kind: 'lab_run', cell_id: 'lab-a1', session_id: 's1' }));
  });

  it('the execute request is sent while the post is still pending', () => {
    const post = vi.fn(() => new Promise<never>(() => undefined));
    const execute = vi.fn();
    render(<LabCell cell={cell} session={{ session_id: 's1' }} postEvent={post} execute={execute} />);
    fireEvent.click(screen.getByRole('button', { name: 'Run' }));
    expect(execute).toHaveBeenCalledTimes(1);
  });

  it('a failed post leaves the cell state unchanged and goes to the queue', async () => {
    const queue = { enqueue: vi.fn() };
    const post = vi.fn(async () => { throw new TypeError('offline'); });
    render(<LabCell cell={cell} session={{ session_id: 's1' }} postEvent={post} queue={queue} execute={vi.fn()} />);
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Run' })));
    expect(queue.enqueue).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/idle|queued|running/i)).toBeTruthy();
  });

  it('no event without a session', () => {
    const post = vi.fn();
    render(<LabCell cell={cell} session={null} postEvent={post} execute={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Run' }));
    expect(post).not.toHaveBeenCalled();
  });
});

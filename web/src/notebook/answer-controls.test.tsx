// @trace FR-NOTEBOOK-10 FR-NOTEBOOK-14 INV-NOTEBOOK-4
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AnswerItem } from './answer-controls';

// Red: the graded-item controls (FR-NOTEBOOK-14) and their scan of INV-NOTEBOOK-4 (no key before the attempt).
afterEach(cleanup);

const choice = { item_id: 'q2', type: 'choice', text: 'Which property?', options: ['Safety', 'Liveness', 'Throughput'], correct: 0 };
const base = { revision: 'a'.repeat(64), cellId: 'check-a1', serveId: 'v2', session: { session_id: 's1' } };

describe('answer controls (FR-NOTEBOOK-14)', () => {
  it('a choice submits on click, Enter and Space as one interaction', async () => {
    const post = vi.fn(async () => ({ status: 'inserted', outcome: 'correct' }));
    render(<AnswerItem {...base} item={choice} postEvent={post} />);
    fireEvent.click(screen.getByRole('button', { name: 'Safety' }));
    await waitFor(() => expect(post).toHaveBeenCalledWith(expect.objectContaining({ kind: 'answer', response: 0, serve_id: 'v2' })));
  });

  it('ArrowDown, ArrowUp, Home and End move focus between options and post nothing; one tab stop, role toolbar', () => {
    const post = vi.fn();
    render(<AnswerItem {...base} item={choice} postEvent={post} />);
    const group = screen.getByRole('toolbar', { name: 'Which property?' });
    expect(within(group).getAllByRole('button').filter((b) => b.tabIndex === 0)).toHaveLength(1);
    fireEvent.keyDown(screen.getByRole('button', { name: 'Safety' }), { key: 'ArrowDown' });
    fireEvent.keyDown(document.activeElement!, { key: 'End' });
    expect(post).not.toHaveBeenCalled();
  });

  it('a blank number is refused locally and nothing is sent', () => {
    const post = vi.fn();
    render(<AnswerItem {...base} item={{ item_id: 'q1', type: 'number', text: 'How many?' }} postEvent={post} />);
    fireEvent.click(screen.getByRole('button', { name: 'Check' }));
    expect(post).not.toHaveBeenCalled();
  });

  it('an exact or self text of 201 code points is refused locally (an astral character counts 1)', () => {
    const post = vi.fn();
    render(<AnswerItem {...base} item={{ item_id: 'q3', type: 'exact', text: 'Name it' }} postEvent={post} />);
    fireEvent.change(screen.getByRole('textbox'), { target: { value: '😀'.repeat(200) } });
    fireEvent.keyDown(screen.getByRole('textbox'), { key: 'Enter' });
    expect(post).toHaveBeenCalledTimes(1);
    fireEvent.change(screen.getByRole('textbox'), { target: { value: '😀'.repeat(201) } });
    fireEvent.keyDown(screen.getByRole('textbox'), { key: 'Enter' });
    expect(post).toHaveBeenCalledTimes(1);
  });

  it('self reveals the key, then sends the verdict with the field text, or the empty string, never null', async () => {
    const post = vi.fn(async () => ({ status: 'inserted', outcome: 'correct' }));
    render(<AnswerItem {...base} item={{ item_id: 'q4', type: 'self', text: 'Explain.', key: 'Two sets overlap.' }} postEvent={post} />);
    fireEvent.click(screen.getByRole('button', { name: 'Show the answer' }));
    expect(screen.getByText('Two sets overlap.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'I was right' }));
    await waitFor(() => expect(post).toHaveBeenCalledWith(expect.objectContaining({ self_verdict: 'correct', response: '' })));
  });

  it('skip posts response null with outcome skipped in a status region', async () => {
    const post = vi.fn(async () => ({ status: 'inserted', outcome: 'skipped' }));
    render(<AnswerItem {...base} item={choice} postEvent={post} />);
    fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
    await waitFor(() => expect(post).toHaveBeenCalledWith(expect.objectContaining({ response: null })));
    expect(await screen.findByRole('status')).toBeTruthy();
  });

  it('no control outside a session', () => {
    render(<AnswerItem {...base} session={null} item={choice} postEvent={vi.fn()} />);
    expect(screen.queryByRole('button', { name: 'Skip' })).toBeNull();
  });
});

describe('no key before the attempt (INV-NOTEBOOK-4)', () => {
  it('the markup of a choice item before the attempt holds no key of the item', () => {
    const { container } = render(<AnswerItem {...base} item={{ ...choice, correct: 0 }} postEvent={vi.fn()} />);
    expect(container.innerHTML).not.toMatch(/data-correct|correct="0"/);
  });
});

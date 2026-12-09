// @trace FR-NOTEBOOK-10 FR-NOTEBOOK-15
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { RecallCard } from './RecallCard';

// Red: the rating buttons of a recall card after its disclosure opens (FR-NOTEBOOK-15).
afterEach(cleanup);

const card = { cell_id: 'recall-a1', kind: 'recall', front: 'What is a term?', back: 'A numbered period.' };

describe('recall rating (FR-NOTEBOOK-15)', () => {
  it('the four buttons appear after the disclosure opens, and the first takes focus', async () => {
    render(<RecallCard card={card} session={{ session_id: 's1' }} postEvent={vi.fn()} />);
    fireEvent.click(screen.getByText('Show answer'));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Again' })));
    for (const word of ['Again', 'Hard', 'Good', 'Easy']) expect(screen.getByRole('button', { name: word })).toBeTruthy();
  });

  it('a click posts recall_rating with cell_id equal to item_id, and the rating is announced in a status region', async () => {
    const post = vi.fn(async () => ({ status: 'inserted' }));
    render(<RecallCard card={card} session={{ session_id: 's1' }} postEvent={post} />);
    fireEvent.click(screen.getByText('Show answer'));
    fireEvent.click(await screen.findByRole('button', { name: 'Hard' }));
    await waitFor(() => expect(post).toHaveBeenCalledWith(expect.objectContaining({ kind: 'recall_rating', cell_id: 'recall-a1', item_id: 'recall-a1', rating: 'hard' })));
    // Green note 2026-12-08 (WEB-NOTEBOOK FR-NOTEBOOK-15): the status text, read without jest-dom.
    expect((await screen.findByRole('status')).textContent).toContain('Hard');
  });

  it('no rating control without a session', () => {
    render(<RecallCard card={card} session={null} postEvent={vi.fn()} />);
    fireEvent.click(screen.getByText('Show answer'));
    expect(screen.queryByRole('button', { name: 'Good' })).toBeNull();
  });

  it("the deck's open state shows a session card's answer and moves no focus to a rating", () => {
    render(<RecallCard card={card} session={{ session_id: 's1' }} postEvent={vi.fn()} open />);
    expect(screen.getByText('A numbered period.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Good' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Good' })).not.toBe(document.activeElement);
  });

  it("the card's front takes the lesson's language", () => {
    render(<RecallCard card={card} session={null} postEvent={vi.fn()} lang="ru" />);
    expect(screen.getByText('What is a term?').getAttribute('lang')).toBe('ru');
  });
});

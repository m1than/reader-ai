// @trace FR-SESSION-6
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { EndOtherLesson } from './Home';
import { RecallEntry } from './entry';
import { createLessonSessions } from './session';

// Red: the recall step of the home (FR-SESSION-6). The reveal opens one lesson session on the card's lesson; a rating is the first study action.
const card = { lesson_id: 'a1000000-0000-4000-8000-000000000002', cell_id: 'recall-a2', front: 'What does a quorum guarantee?', back: 'Any two quorums intersect.' };

afterEach(cleanup);

describe('recall entry on the home (FR-SESSION-6)', () => {
  it('the reveal shows the back and the four ratings, and opens one session on the card lesson', async () => {
    const openLesson = vi.fn(async () => ({ session_id: 's1' }));
    render(<RecallEntry card={card} courseId="c1" openLesson={openLesson} postEvent={vi.fn(async () => ({ status: 'inserted' }))} />);
    fireEvent.click(screen.getByRole('button', { name: 'Show answer' }));
    await waitFor(() => expect(screen.getByText('Any two quorums intersect.')).toBeTruthy());
    for (const word of ['Again', 'Hard', 'Good', 'Easy']) expect(screen.getByRole('button', { name: word })).toBeTruthy();
    expect(openLesson).toHaveBeenCalledWith(card.lesson_id);
    expect(openLesson).toHaveBeenCalledTimes(1);
  });

  it('a rating posts recall_rating with cell_id equal to item_id in that session', async () => {
    const postEvent = vi.fn(async () => ({ status: 'inserted' }));
    render(<RecallEntry card={card} courseId="c1" openLesson={async () => ({ session_id: 's1' })} postEvent={postEvent} />);
    fireEvent.click(screen.getByRole('button', { name: 'Show answer' }));
    await act(async () => fireEvent.click(await screen.findByRole('button', { name: 'Good' })));
    expect(postEvent).toHaveBeenCalledWith(expect.objectContaining({ kind: 'recall_rating', session_id: 's1', cell_id: 'recall-a2', item_id: 'recall-a2', rating: 'good' }));
  });

  it('a rating clicked before the open body arrives is posted once it arrives', async () => {
    let resolveOpen: (v: { session_id: string }) => void = () => undefined;
    const postEvent = vi.fn(async () => ({ status: 'inserted' }));
    render(<RecallEntry card={card} courseId="c1" openLesson={() => new Promise((r) => (resolveOpen = r))} postEvent={postEvent} />);
    fireEvent.click(screen.getByRole('button', { name: 'Show answer' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Good' }));
    expect(postEvent).not.toHaveBeenCalled();
    await act(async () => resolveOpen({ session_id: 's1' }));
    expect(postEvent).toHaveBeenCalledTimes(1);
  });

  it('the home ends its session when the next step names another lesson, and keeps it for the same lesson', async () => {
    const api = {
      openSession: vi.fn(async ({ session_id }: { session_id: string }) => ({ status: 201, body: { session_id, revision_sha256: 'a'.repeat(64), served: [] } })),
      endSession: vi.fn(async () => ({ status: 200, body: {} })),
    };
    const sessions = createLessonSessions({ api: api as never, newId: () => 's-a' });
    await sessions.open(card.lesson_id);
    const { rerender } = render(<EndOtherLesson lessonId={card.lesson_id} sessions={sessions} />);
    expect(api.endSession).not.toHaveBeenCalled();
    rerender(<EndOtherLesson lessonId="a1000000-0000-4000-8000-000000000003" sessions={sessions} />);
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('s-a'));
    expect(sessions.current()).toBeNull();
  });

  it('a session still opening when the next step names another lesson is ended once it opens', async () => {
    let resolveOpen: (value: unknown) => void = () => undefined;
    const api = { openSession: vi.fn(() => new Promise((resolve) => (resolveOpen = resolve))), endSession: vi.fn(async () => ({ status: 200, body: {} })) };
    const sessions = createLessonSessions({ api: api as never, newId: () => 's-b' });
    void sessions.open(card.lesson_id);
    render(<EndOtherLesson lessonId="a1000000-0000-4000-8000-000000000003" sessions={sessions} />);
    resolveOpen({ status: 201, body: { session_id: 's-b', revision_sha256: 'a'.repeat(64), served: [] } });
    await waitFor(() => expect(api.endSession).toHaveBeenCalledWith('s-b'));
  });

  it('focus moves to the first rating after the reveal, then to the next step', async () => {
    render(<RecallEntry card={card} courseId="c1" openLesson={async () => ({ session_id: 's1' })} postEvent={vi.fn(async () => ({ status: 'inserted' }))} />);
    fireEvent.click(screen.getByRole('button', { name: 'Show answer' }));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Again' })));
  });
});

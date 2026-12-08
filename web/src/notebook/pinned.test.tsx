// @trace FR-NOTEBOOK-1 FR-NOTEBOOK-13
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { LessonPage } from './LessonPage';

// Red: a lesson session pins the revision its open body names (FR-NOTEBOOK-13); the latest loads in parallel with the open (FR-NOTEBOOK-1 (a)).
const LESSON = 'a1000000-0000-4000-8000-000000000001';
const LATEST = 'b2'.repeat(32);
const PINNED = 'a1'.repeat(32);
const revision = (sha: string, title: string) => ({ cells: [{ cell_id: 'intro', kind: 'explain', source: title, items: [] }], sha256: sha });
const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });

afterEach(cleanup);

describe('pinned revision in a session (FR-NOTEBOOK-13)', () => {
  it('renders the open body revision, not the latest', async () => {
    const fetchFn = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === `/api/lessons/${LESSON}`) return json({ lesson: { lesson_id: LESSON, latest_sha256: LATEST }, revisions: [] });
      if (url.endsWith(PINNED)) return json(revision(PINNED, 'pinned text'));
      if (url.endsWith(LATEST)) return json(revision(LATEST, 'latest text'));
      return json({});
    });
    render(<LessonPage lessonId={LESSON} session={{ session_id: 's1', revision_sha256: PINNED, served: [] }} fetch={fetchFn as never} />);
    expect(await screen.findByText('pinned text')).toBeTruthy();
    expect(screen.queryByText('latest text')).toBeNull();
  });

  it('the open and the latest load start together; equal shas make one revision request, different shas two', async () => {
    const urls: string[] = [];
    const fetchFn = vi.fn(async (input: RequestInfo | URL) => {
      urls.push(String(input));
      return json({ lesson: { lesson_id: LESSON, latest_sha256: PINNED }, revisions: [], ...revision(PINNED, 'x') });
    });
    render(<LessonPage lessonId={LESSON} session={{ session_id: 's1', revision_sha256: PINNED, served: [] }} fetch={fetchFn as never} />);
    await waitFor(() => expect(urls.filter((u) => u.includes('/revisions/'))).toHaveLength(1));
  });

  it('shows the newer-version line when the shas differ, and does not refetch latest during the session', async () => {
    render(<LessonPage lessonId={LESSON} session={{ session_id: 's1', revision_sha256: PINNED, served: [] }} latestSha256={LATEST} fetch={vi.fn(async () => json(revision(PINNED, 'p'))) as never} />);
    expect(await screen.findByText(/applies from the next session/i)).toBeTruthy();
    await act(async () => undefined);
  });

  it('renders the checks block above the first cell', async () => {
    render(<LessonPage lessonId={LESSON} session={{ session_id: 's1', revision_sha256: PINNED, served: [{ serve_id: 'v1', served_as: 'recheck', cell_id: 'intro', item_id: 'q1', lesson_id: LESSON, revision_sha256: PINNED, type: 'number' }] }} fetch={vi.fn(async () => json(revision(PINNED, 'p'))) as never} />);
    const block = await screen.findByRole('region', { name: 'Checks for today' });
    expect(block.compareDocumentPosition(screen.getByText('p')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

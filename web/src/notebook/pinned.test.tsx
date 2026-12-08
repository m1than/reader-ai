// @trace FR-NOTEBOOK-1 FR-NOTEBOOK-13
import { cleanup, render, screen, waitFor, act } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { load } from '../app/testing/load';

// Red: a lesson session pins the revision its open body names (FR-NOTEBOOK-13); the latest loads in parallel with the open
// (FR-NOTEBOOK-1 (a)). Green note 2026-12-08 (WEB-NOTEBOOK FR-NOTEBOOK-13): mounted through AppRoot, as design.test.tsx does.
const LESSON = 'a1000000-0000-4000-8000-000000000001';
const LATEST = 'b2'.repeat(32);
const PINNED = 'a1'.repeat(32);
const me = { id: '0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10', handle: 'ivan', role: 'owner', display_name: 'Ivan', consent: { evaluation: true, tuning: false } };
const lesson = (sha: string) => ({ lesson_id: LESSON, course_id: 'c1', course_title: 'Course', ordinal: 1, title: 'Lesson', updated_at: '2026-12-01T10:00:00+00:00', latest_sha256: sha, version: 1 });
const notebook = (title: string) => ({ nbformat: 4, nbformat_minor: 5, metadata: {}, cells: [{ cell_type: 'markdown', id: 'intro', source: title, metadata: { reader: { kind: 'explain' } } }] });
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

afterEach(cleanup);

const mount = async (opts: { latest: string; pinned: string | null; served?: unknown[]; titles?: Record<string, string> }) => {
  const { AppRoot } = await load(() => import('../app/AppRoot'));
  const urls: string[] = [];
  const titles = opts.titles ?? { [PINNED]: 'pinned text', [LATEST]: 'latest text' };
  const fetchFn = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    urls.push(url);
    if (url === '/api/me') return json(200, me);
    if (url === '/api/lessons') return json(200, { lessons: [lesson(opts.latest)] });
    if (url === `/api/lessons/${LESSON}`) return json(200, { lesson: lesson(opts.latest), revisions: [] });
    if (url === '/api/learner/sessions') {
      if (opts.pinned === null) return json(404, { error: 'lesson_unknown' });
      return json(201, { session_id: 's1', session_kind: 'lesson', lesson_id: LESSON, revision_sha256: opts.pinned, diagram_roles: null, rules_version: 1, registry_version: 1, served: opts.served ?? [] });
    }
    const rev = /\/revisions\/([0-9a-f]{64})$/.exec(url);
    if (rev) return json(200, notebook(titles[rev[1]!] ?? 'other'));
    return json(404, { error: 'not_found' });
  });
  await act(async () => {
    render(<AppRoot initialPath={`/lessons/${LESSON}`} fetch={fetchFn as unknown as typeof fetch} navigateAway={vi.fn()} />);
  });
  return { urls };
};

describe('pinned revision in a session (FR-NOTEBOOK-13)', () => {
  it('renders the open body revision, not the latest', async () => {
    await mount({ latest: LATEST, pinned: PINNED });
    expect(await screen.findByText('pinned text')).toBeTruthy();
    expect(screen.queryByText('latest text')).toBeNull();
  });

  it('the open and the latest load start together; equal shas make one revision request, different shas two', async () => {
    const same = await mount({ latest: PINNED, pinned: PINNED });
    await waitFor(() => expect(same.urls.filter((u) => u.includes('/revisions/'))).toHaveLength(1));
    expect(same.urls).toContain('/api/learner/sessions');
    cleanup();
    const different = await mount({ latest: LATEST, pinned: PINNED });
    await waitFor(() => expect(different.urls.filter((u) => u.includes('/revisions/'))).toHaveLength(2));
    expect(different.urls).toContain('/api/learner/sessions');
  });

  it('shows the newer-version line when the shas differ, and does not refetch latest during the session', async () => {
    const { urls } = await mount({ latest: LATEST, pinned: PINNED });
    expect(await screen.findByText(/applies from the next session/i)).toBeTruthy();
    await act(async () => undefined);
    expect(urls.filter((u) => u === `/api/lessons/${LESSON}/revisions/${LATEST}`)).toHaveLength(1);
  });

  it('renders the checks block above the first cell', async () => {
    const served = [{ serve_id: 'v1', served_as: 'recheck', cell_id: 'intro', item_id: 'q1', lesson_id: LESSON, revision_sha256: PINNED, type: 'number' }];
    await mount({ latest: PINNED, pinned: PINNED, served, titles: { [PINNED]: 'p' } });
    const block = await screen.findByRole('region', { name: 'Checks for today' });
    expect(block.compareDocumentPosition(await screen.findByText('p')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

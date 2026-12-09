// @trace FR-SESSION-10
// [unit] Close on the lesson page counts what the learner did in the lesson's own cells, not only the served checks
// (code review round 2, finding 7): an answer to a cell's graded question and a lab run.
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { load } from '../app/testing/load';

afterEach(cleanup);

const LESSON = 'a1000000-0000-4000-8000-000000000001';
const SHA = 'a1'.repeat(32);
const me = { id: '0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10', handle: 'ivan', role: 'owner', display_name: 'Ivan', consent: { evaluation: true, tuning: false } };
const lesson = { lesson_id: LESSON, course_id: 'c1', course_title: 'Course', ordinal: 1, title: 'Lesson', updated_at: '2026-12-01T10:00:00+00:00', latest_sha256: SHA, version: 1 };
const notebook = {
  nbformat: 4,
  nbformat_minor: 5,
  metadata: {},
  cells: [
    {
      cell_type: 'markdown',
      id: 'diag-1',
      source: 'Pretest',
      metadata: { reader: { kind: 'diagnostic', routes: {}, questions: [{ id: 'd1', text: 'Which property holds?', concepts: ['quorum'], answer: { type: 'choice', options: ['Safety', 'Liveness'], correct: 0 } }] } },
    },
    { cell_type: 'code', id: 'lab-1', source: 'print(1)', outputs: [], execution_count: null, metadata: { reader: { kind: 'lab' } } },
  ],
};
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

describe('Close counts the lesson view\'s own posts (FR-SESSION-10)', () => {
  it('an answered cell question and a lab run are in the summary', async () => {
    const { AppRoot } = await load(() => import('../app/AppRoot'));
    const events: { kind: string; cell_id?: string }[] = [];
    const fetchFn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === '/api/me') return json(200, me);
      if (url === '/api/lessons') return json(200, { lessons: [lesson] });
      if (url === `/api/lessons/${LESSON}`) return json(200, { lesson, revisions: [] });
      if (url === `/api/lessons/${LESSON}/revisions/${SHA}`) return json(200, notebook);
      if (url === '/api/learner/sessions') return json(201, { session_id: 's1', session_kind: 'lesson', lesson_id: LESSON, revision_sha256: SHA, diagram_roles: null, rules_version: 1, registry_version: 1, served: [] });
      if (url === '/api/learner/events') {
        const event = (JSON.parse(String(init?.body)) as { events: { id: string; kind: string; cell_id?: string }[] }).events[0]!;
        events.push(event);
        return json(200, { results: [{ id: event.id, status: 'inserted', ...(event.kind === 'answer' ? { outcome: 'correct', attempt: 1 } : {}) }] });
      }
      if (url.startsWith('/api/learner/sessions/')) return json(200, { session_id: 's1', ended: true });
      if (url.startsWith('/api/habit/plan')) return json(200, { studied_today: false });
      return json(404, { error: 'not_found' });
    });
    await act(async () => {
      render(<AppRoot initialPath={`/lessons/${LESSON}`} fetch={fetchFn as unknown as typeof fetch} navigateAway={vi.fn()} />);
    });
    fireEvent.click(await screen.findByRole('button', { name: 'Safety' }, { timeout: 10_000 }));
    await waitFor(() => expect(events.map((e) => e.kind)).toEqual(['answer']));
    fireEvent.click(screen.getByRole('button', { name: /^run$/i }));
    await waitFor(() => expect(events.map((e) => e.kind)).toEqual(['answer', 'lab_run']));
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(await screen.findByText('1 answers counted')).toBeTruthy();
    expect(await screen.findByText('2 cells studied')).toBeTruthy();
  }, 30_000);
});

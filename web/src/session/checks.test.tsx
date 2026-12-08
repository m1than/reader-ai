// @trace FR-SESSION-18 VEC-SESSION-3
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { parse } from 'yaml';
import { readText } from '../app/testing/fixtures';
import { ServedChecks, checksOf } from './checks';

// Red: served checks first (FR-SESSION-18), from VEC-SESSION-3's open bodies (spec/fixtures/WEB-SESSION/served.yaml).
afterEach(cleanup);

const fixture = parse(readText('spec/fixtures/WEB-SESSION/served.yaml'), { merge: true }) as { cases: { id: string; response: { body: { served: unknown[] } }; expect: { checks: { serve_id: string }[] } }[] };

describe('served checks (FR-SESSION-18)', () => {
  it('lists recheck and dispute entries first in served order, and review entries are not checks', () => {
    for (const c of fixture.cases) {
      // Green note 2026-12-08 (WEB-SESSION FR-SESSION-18): the open body is the case's response.body.
      const checks = checksOf(c.response.body as never);
      // Green note 2026-12-08 (WEB-SESSION FR-SESSION-18): VEC-SESSION-3's expect.checks is the list of checks.
      expect(checks.map((x) => x.serve_id)).toEqual(c.expect.checks.map((x) => x.serve_id));
    }
  });

  it('renders each check from its own lesson and revision with its serve_id; Skip posts response null', async () => {
    const postEvent = vi.fn(async () => ({ status: 'inserted' }));
    render(<ServedChecks checks={[{ serve_id: 'v1', lesson_id: 'l1', revision_sha256: 'a'.repeat(64), cell_id: 'c1', item_id: 'q1', served_as: 'dispute', type: 'number' }]} postEvent={postEvent} session_id="s1" />);
    fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
    await waitFor(() => expect(postEvent).toHaveBeenCalledWith(expect.objectContaining({ kind: 'answer', serve_id: 'v1', response: null })));
  });

  it('the lesson view block and the session bar count the unanswered checks', () => {
    render(<ServedChecks checks={[{ serve_id: 'v1', lesson_id: 'l1', revision_sha256: 'a'.repeat(64), cell_id: 'c1', item_id: 'q1', served_as: 'recheck', type: 'number' }]} postEvent={vi.fn()} session_id="s1" bar />);
    expect(screen.getByText('Unanswered: 1')).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Checks for today' })).toBeTruthy();
  });

  it('shows one check at a time, Next brings the next, and the bar count falls with each answer', async () => {
    const revision = vi.fn(async () => REVISION);
    const postEvent = vi.fn(async () => ({ status: 'inserted', outcome: 'correct' }));
    const checks = [
      { serve_id: 'v1', lesson_id: 'l1', revision_sha256: 'a'.repeat(64), cell_id: 'c1', item_id: 'q1', served_as: 'recheck', type: 'choice' },
      { serve_id: 'v2', lesson_id: 'l1', revision_sha256: 'a'.repeat(64), cell_id: 'c1', item_id: 'q2', served_as: 'dispute', type: 'choice' },
    ];
    render(<ServedChecks checks={checks} postEvent={postEvent} session_id="s1" bar revision={revision} />);
    expect(await screen.findByText('First question?')).toBeTruthy();
    expect(screen.queryByText('Second question?')).toBeNull();
    expect(screen.getByText('Unanswered: 2')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Safety' }));
    await waitFor(() => expect(screen.getByText('Unanswered: 1')).toBeTruthy());
    expect(screen.queryByText('Second question?')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(await screen.findByText('Second question?')).toBeTruthy();
    expect(screen.queryByText('First question?')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Liveness' }));
    await waitFor(() => expect(screen.getByText('Unanswered: 0')).toBeTruthy());
  });

  it('answers post into the session the checks were served in', async () => {
    const postEvent = vi.fn(async () => ({ status: 'inserted', outcome: 'correct' }));
    render(<ServedChecks checks={[{ serve_id: 'v7', lesson_id: 'l1', revision_sha256: 'a'.repeat(64), cell_id: 'c1', item_id: 'q1', served_as: 'recheck', type: 'number' }]} postEvent={postEvent} session_id="s-served" />);
    fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
    await waitFor(() => expect(postEvent).toHaveBeenCalledWith(expect.objectContaining({ kind: 'answer', session_id: 's-served', serve_id: 'v7' })));
  });
});

// Two choice items of one check cell, for the one-at-a-time case.
const REVISION = {
  cells: [
    {
      id: 'c1',
      metadata: {
        reader: {
          kind: 'check',
          items: [
            { id: 'q1', text: 'First question?', answer: { type: 'choice', options: ['Safety', 'Liveness'], correct: 0 } },
            { id: 'q2', text: 'Second question?', answer: { type: 'choice', options: ['Safety', 'Liveness'], correct: 1 } },
          ],
        },
      },
    },
  ],
};

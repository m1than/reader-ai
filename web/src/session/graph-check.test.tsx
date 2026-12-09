// @trace FR-SESSION-8 FR-SESSION-18
// [unit] A graph item served outside a lesson cell (a review item, a re-check, a dispute item) is answered with the graph
// control, and its pairs post as the answer with the serve id (code review round 2, finding 6).
import '../diagram/testing';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { spec } from '../diagram/testing';
import { fakes } from '../diagram/testing-canvas';
import { CheckItem } from './checks';

vi.mock('../diagram/Canvas', () => import('../diagram/testing-canvas'));

const s = spec('graph-en');
const revision = {
  metadata: { reader: { diagrams: [s] } },
  cells: [{ id: 'k', metadata: { reader: { kind: 'check', items: [{ id: 'g1', text: 'Draw it', answer: { type: 'graph', diagram: s.id, rel: 'causes' } }] } } }],
};
const check = { serve_id: 'v9', lesson_id: 'l1', revision_sha256: 'a1'.repeat(32), cell_id: 'k', item_id: 'g1', served_as: 'review' };

afterEach(cleanup);

describe('a served graph item (FR-SESSION-8, FR-SESSION-18)', () => {
  it('renders the graph control and posts its pairs as the answer, with the serve id', async () => {
    const postEvent = vi.fn(async () => ({ status: 'inserted', outcome: 'wrong' }));
    const onOutcome = vi.fn();
    const { container } = render(
      <CheckItem check={check} session={{ session_id: 's1' }} postEvent={postEvent as never} revision={async () => revision} type="graph" onOutcome={onOutcome} />,
    );
    await waitFor(() => expect(fakes.find((f) => f.props.role === 'draw')).toBeDefined(), { timeout: 10_000 });
    const [a, b] = within(container).getAllByRole('combobox');
    fireEvent.change(a!, { target: { value: 'sun' } });
    fireEvent.change(b!, { target: { value: 'heat' } });
    fireEvent.click(within(container).getByRole('button', { name: 'Add arrow' }));
    fireEvent.click(screen.getByRole('button', { name: 'Submit' }));
    await waitFor(() =>
      expect(postEvent).toHaveBeenCalledWith(
        expect.objectContaining({ kind: 'answer', session_id: 's1', cell_id: 'k', item_id: 'g1', serve_id: 'v9', response: [['sun', 'heat']] }),
      ),
    );
    await waitFor(() => expect(onOutcome).toHaveBeenCalledWith('wrong'));
  });

  it('reports a refused answer to its caller as refused, as an answer item does', async () => {
    const postEvent = vi.fn(async () => ({ status: 'refused', code: 'session_ended' }));
    const onOutcome = vi.fn();
    const { container } = render(
      <CheckItem check={check} session={{ session_id: 's1' }} postEvent={postEvent as never} revision={async () => revision} type="graph" onOutcome={onOutcome} />,
    );
    await waitFor(() => expect(fakes.find((f) => f.props.role === 'draw')).toBeDefined(), { timeout: 10_000 });
    const [a, b] = within(container).getAllByRole('combobox');
    fireEvent.change(a!, { target: { value: 'sun' } });
    fireEvent.change(b!, { target: { value: 'heat' } });
    fireEvent.click(within(container).getByRole('button', { name: 'Add arrow' }));
    fireEvent.click(screen.getByRole('button', { name: 'Submit' }));
    await waitFor(() => expect(onOutcome).toHaveBeenCalledWith('refused'));
    expect(onOutcome).not.toHaveBeenCalledWith('wrong');
  });
});

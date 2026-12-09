// @trace FR-DIAGRAM-13
// Diagram events: one diagram_shown per first display, none on re-render, none for a graph item, for a `none` view
// only once opened; the diagram_drawn body; no event id, role or version field; nothing without a session; a failed
// post retried 3 times at 1, 2 and 4 s with the same body, then dropped; a 4xx or a 200 is final.
import './testing';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { DiagramView } from './DiagramView';
import { GraphAnswer } from './GraphAnswer';
import { EVENTS_PATH, type Post, drawnEvent, postEvent } from './events';
import { fakes } from './testing-canvas';
import { spec } from './testing';

vi.mock('./Canvas', () => import('./testing-canvas'));

const ok = () => vi.fn<Post>(async () => new Response('{}', { status: 200 }));
const SID = '7c1e9a52-3b0d-4f6e-8a21-5d9c0b7e4f13';

describe('diagram_shown (FR-DIAGRAM-13)', () => {
  it('posts once per first display with ids only, and not again on re-render', async () => {
    const post = ok();
    const { rerender } = render(<DiagramView spec={spec('worked-en')} role="worked" lang="en" cellId="c1" sessionId={SID} post={post} />);
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post).toHaveBeenCalledWith(EVENTS_PATH, { events: [{ kind: 'diagram_shown', session_id: SID, cell_id: 'c1', diagram_id: 'dia:synthetic-cache' }] });
    rerender(<DiagramView spec={spec('worked-en')} role="worked" lang="en" cellId="c1" sessionId={SID} post={post} />);
    await new Promise((r) => setTimeout(r, 20));
    expect(post).toHaveBeenCalledTimes(1);
  });

  it('posts for a none view only when it is opened', async () => {
    const post = ok();
    render(<DiagramView spec={spec('draw-en')} role="none" lang="en" cellId="c-none" sessionId={SID} post={post} />);
    await new Promise((r) => setTimeout(r, 20));
    expect(post).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Show diagram' }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  });

  it('posts nothing without a learner session, and nothing for a graph item', async () => {
    const post = ok();
    render(<DiagramView spec={spec('worked-en')} role="worked" lang="en" cellId="c-pre" sessionId={null} post={post} />);
    render(<GraphAnswer item={{ cell_id: 'k', item_id: 'g1', answer: { type: 'graph', diagram: 'dia:synthetic-graph', rel: 'causes' } }} spec={spec('graph-en')} lang="en" submit={async () => 'correct'} />);
    await new Promise((r) => setTimeout(r, 30));
    expect(post).not.toHaveBeenCalled();
  });
});

describe('diagram_drawn (FR-DIAGRAM-13)', () => {
  it('posts the drawn pairs (shown edges left out) and the client counts on Check', async () => {
    const post = ok();
    const s = spec('completion-ru');
    render(<DiagramView spec={s} role="completion" lang="ru" cellId="c-comp" sessionId={SID} post={post} />);
    await waitFor(() => expect(fakes.some((f) => f.props.spec === s)).toBe(true), { timeout: 10_000 });
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    const selects = screen.getAllByRole('combobox');
    fireEvent.change(selects[0]!, { target: { value: 'rain' } });
    fireEvent.change(selects[1]!, { target: { value: 'river' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add arrow' }));
    fireEvent.change(selects[0]!, { target: { value: 'sea' } });
    fireEvent.change(selects[1]!, { target: { value: 'cloud' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add arrow' }));
    fireEvent.click(screen.getByRole('button', { name: 'Check' }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    const body = post.mock.calls[1]?.[1] as { events: Record<string, unknown>[] };
    expect(body.events).toHaveLength(1);
    const ev = body.events[0]!;
    expect(Object.keys(ev).sort()).toEqual(['cell_id', 'client', 'diagram_id', 'kind', 'pairs', 'session_id']);
    expect(ev.kind).toBe('diagram_drawn');
    expect(ev.pairs).toEqual([['rain', 'river'], ['sea', 'cloud']]);
    expect(ev.client).toEqual({ unbound_arrows: 0, undirected_arrows: 0, free_texts: 0 });
  });

  it('builds no event id, role or version field', () => {
    const e = drawnEvent(SID, 'c', 'dia:x', { pairs: [['a', 'b']], unbound_arrows: 1, undirected_arrows: 2, free_texts: 9999, new_shapes: 4 });
    expect(e).toEqual({ kind: 'diagram_drawn', session_id: SID, cell_id: 'c', diagram_id: 'dia:x', pairs: [['a', 'b']], client: { unbound_arrows: 1, undirected_arrows: 2, free_texts: 500 } });
  });
});

describe('postEvent retries (FR-DIAGRAM-13)', () => {
  const event = { kind: 'diagram_shown' as const, session_id: SID, cell_id: 'c', diagram_id: 'dia:x' };

  it('retries a network error and a 5xx 3 times at 1, 2 and 4 s with the same body, then drops it', async () => {
    const sleeps: number[] = [];
    const post = vi.fn<Post>().mockRejectedValueOnce(new TypeError('network')).mockResolvedValue(new Response(null, { status: 503 }));
    await expect(postEvent(post, event, async (ms) => void sleeps.push(ms))).resolves.toBe(false);
    expect(post).toHaveBeenCalledTimes(4);
    expect(sleeps).toEqual([1000, 2000, 4000]);
    for (const call of post.mock.calls) expect(call).toEqual([EVENTS_PATH, { events: [event] }]);
  });

  it('treats a 4xx and a 200 (refused or not) as final', async () => {
    for (const status of [400, 401, 200]) {
      const post = vi.fn<Post>(async () => new Response('{"results":[{"status":"refused"}]}', { status }));
      await expect(postEvent(post, event, async () => undefined)).resolves.toBe(true);
      expect(post).toHaveBeenCalledTimes(1);
    }
  });
});

// @trace FR-DIAGRAM-1 FR-DIAGRAM-5
// A rejected lazy import renders the text equivalent and its line; a spec validate refuses renders only its line (no
// canvas, no text equivalent, no post, no answer control).
import './testing';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { DiagramView } from './DiagramView';
import { GraphAnswer } from './GraphAnswer';
import { spec } from './testing';

vi.mock('./Canvas', () => Promise.reject(new Error('chunk failed to load')));

describe('loading and refusals', () => {
  it('a rejected lazy import shows the text equivalent and "The diagram could not be loaded." with no retry', async () => {
    const post = vi.fn(async () => new Response(null, { status: 204 }));
    render(<DiagramView spec={spec('worked-en')} role="worked" lang="en" cellId="c" sessionId={null} post={post} />);
    expect(await screen.findByText('The diagram could not be loaded.')).toBeTruthy();
    expect(screen.getAllByText(/Request → flows to → Cache lookup/).length).toBeGreaterThan(0);
    expect(screen.queryByRole('button', { name: /retry/i })).toBeNull();
  });

  it('a refused spec renders only its line: no canvas, no text equivalent, no post, no answer control', async () => {
    const post = vi.fn(async () => new Response(null, { status: 204 }));
    const { container } = render(<DiagramView spec={{ id: 'dia:x', nodes: [], edges: [] }} role="worked" lang="en" cellId="c" sessionId="s" post={post} />);
    expect(screen.getByText('This diagram cannot be shown.')).toBeTruthy();
    expect(container.querySelector('[data-diagram-canvas]')).toBeNull();
    expect(container.querySelector('details')).toBeNull();
    const graph = render(<GraphAnswer item={{ cell_id: 'k', item_id: 'g', answer: { type: 'graph', diagram: 'dia:x', rel: 'causes' } }} spec={{ id: 'dia:x' }} lang="en" submit={async () => 'correct'} />);
    expect(graph.container.querySelector('select, button')).toBeNull();
    await new Promise((r) => setTimeout(r, 20));
    expect(post).not.toHaveBeenCalled();
  });
});


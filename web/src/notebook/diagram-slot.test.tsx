// @trace FR-NOTEBOOK-1 FR-NOTEBOOK-17
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import lesson from '../../../spec/fixtures/WEB-DIAGRAM/lesson.json';
import { DiagramSlot, diagramPost, graphOutcome, sourceWithoutDiagramFences } from './diagram-slot';

// Red: the diagram slot after an explain or tradeoff cell (FR-NOTEBOOK-17) and the source render (FR-NOTEBOOK-1 (b)).
afterEach(cleanup);

const SRC = 'Intro\n\n```mermaid reader-diagram\ngraph TD\n```\n\nAfter';
// The notebook's diagrams (WEB-DIAGRAM's fixture); the cell names one of them by its id string.
const specs = lesson.metadata.reader.diagrams;
const DIAGRAM = 'dia:synthetic-max';
const slot = (over: Partial<Parameters<typeof DiagramSlot>[0]>) => (
  <DiagramSlot cellId="explain-1" cell={{ kind: 'explain', diagram: DIAGRAM }} specs={specs} lang="en" roles={null} sessionId="s1" post={vi.fn(async () => ({ status: 'inserted' }))} {...over} />
);

describe('diagram slot and source render (FR-NOTEBOOK-17, FR-NOTEBOOK-1 (b))', () => {
  it('skips the mermaid reader-diagram fence and keeps the rest of an explain source', () => {
    expect(sourceWithoutDiagramFences(SRC)).toBe('Intro\n\n\n\nAfter');
  });

  it('the slot renders the diagram after an explain cell that names it, and nothing for a check cell', () => {
    const { container } = render(slot({}));
    expect(container.querySelector('.diagram')).not.toBeNull();
    cleanup();
    const check = render(slot({ cell: { kind: 'check', diagram: DIAGRAM } }));
    expect(check.container.querySelector('.diagram')).toBeNull();
  });

  it('takes the role from diagram_roles: none collapses the diagram, and worked when absent or with no session', () => {
    // Each case mounts its own view: the diagram view reads its role once, at mount.
    render(slot({ roles: { [DIAGRAM]: 'none' } }));
    expect(screen.getByRole('button', { name: 'Show diagram' })).toBeTruthy();
    cleanup();
    render(slot({ roles: {} }));
    expect(screen.queryByRole('button', { name: 'Show diagram' })).toBeNull();
    cleanup();
    render(slot({ roles: { [DIAGRAM]: 'none' }, sessionId: null }));
    expect(screen.queryByRole('button', { name: 'Show diagram' })).toBeNull();
  });

  it('posts nothing without a session, and the poster adapter sends the event with no id and reports failure as 503', async () => {
    const post = vi.fn(async (_event: unknown) => ({ status: 'inserted' }));
    render(slot({ sessionId: null, post: post as never }));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(post).not.toHaveBeenCalled();
    const adapt = diagramPost(post as never);
    const res = await adapt('/api/learner/events', { events: [{ kind: 'diagram_shown', session_id: 's1', cell_id: 'c', diagram_id: DIAGRAM }] });
    expect(res.status).toBe(200);
    expect(post).toHaveBeenCalledWith({ kind: 'diagram_shown', session_id: 's1', cell_id: 'c', diagram_id: DIAGRAM });
    expect(post.mock.calls[0]?.[0]).not.toHaveProperty('id');
    const failing = diagramPost(vi.fn(async () => ({ status: 'failed' })) as never);
    expect((await failing('/api/learner/events', { events: [{}] })).status).toBe(503);
  });

  it('a lesson session posts diagram_shown through the session poster, with no id', async () => {
    const post = vi.fn(async (_event: unknown) => ({ status: 'inserted' }));
    render(slot({ sessionId: 's-shown', post: post as never }));
    await waitFor(() => expect(post).toHaveBeenCalledWith({ kind: 'diagram_shown', session_id: 's-shown', cell_id: 'explain-1', diagram_id: DIAGRAM }));
    expect(post.mock.calls[0]?.[0]).not.toHaveProperty('id');
  });

  it('a server wrong resolves a graph item as incorrect', () => {
    expect(graphOutcome('wrong')).toBe('incorrect');
    expect(graphOutcome('correct')).toBe('correct');
    expect(graphOutcome('skipped')).toBe('skipped');
  });
});

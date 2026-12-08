// @trace FR-NOTEBOOK-1 FR-NOTEBOOK-17
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { DiagramSlot, graphOutcome, sourceWithoutDiagramFences } from './diagram-slot';

// Red: the diagram slot after an explain or tradeoff cell (FR-NOTEBOOK-17) and the source render (FR-NOTEBOOK-1 (b)).
afterEach(cleanup);

const SRC = 'Intro\n\n```mermaid reader-diagram\ngraph TD\n```\n\nAfter';

describe('diagram slot and source render (FR-NOTEBOOK-17, FR-NOTEBOOK-1 (b))', () => {
  it('skips the mermaid reader-diagram fence and keeps the rest of an explain source', () => {
    expect(sourceWithoutDiagramFences(SRC)).toBe('Intro\n\n\n\nAfter');
  });

  it('the slot follows the source of an explain cell, and not a check cell', () => {
    render(<DiagramSlot cell={{ kind: 'explain', metadata: { reader: { diagram: { id: 'd1' } } } }} roles={{}} sessionId="s1" post={vi.fn()} />);
    expect(screen.getByTestId('diagram-slot')).toBeTruthy();
    cleanup();
    render(<DiagramSlot cell={{ kind: 'check', metadata: { reader: { diagram: { id: 'd1' } } } }} roles={{}} sessionId="s1" post={vi.fn()} />);
    expect(screen.queryByTestId('diagram-slot')).toBeNull();
  });

  it('takes the role from diagram_roles, worked when absent, and sessionId null in a review session', () => {
    const { rerender } = render(<DiagramSlot cell={{ kind: 'explain', metadata: { reader: { diagram: { id: 'd1' } } } }} roles={{ d1: 'exam' }} sessionId="s1" post={vi.fn()} />);
    expect(screen.getByTestId('diagram-slot').getAttribute('data-role')).toBe('exam');
    rerender(<DiagramSlot cell={{ kind: 'explain', metadata: { reader: { diagram: { id: 'd1' } } } }} roles={null} sessionId={null} post={vi.fn()} />);
    expect(screen.getByTestId('diagram-slot').getAttribute('data-role')).toBe('worked');
  });

  it('a graph item submits its pairs and a server wrong resolves incorrect', () => {
    expect(graphOutcome('wrong')).toBe('incorrect');
    expect(graphOutcome('correct')).toBe('correct');
    expect(graphOutcome('skipped')).toBe('skipped');
  });
});

// @trace FR-SESSION-16
import { describe, expect, it, vi } from 'vitest';
import { diagramRole, diagramEvent } from './diagram-events';

// Red: diagram roles and diagram events in a session (FR-SESSION-16). Diagram events go in lesson sessions only and carry no id.
describe('diagram roles and events (FR-SESSION-16)', () => {
  it('the role comes from diagram_roles, worked when absent or null', () => {
    expect(diagramRole({ diagram_roles: { d1: 'exam' } }, 'd1')).toBe('exam');
    expect(diagramRole({ diagram_roles: {} }, 'd1')).toBe('worked');
    expect(diagramRole({ diagram_roles: null }, 'd1')).toBe('worked');
  });

  it('posts diagram events with the session id and without an id or a server-derived key, in a lesson session', () => {
    const e = diagramEvent('diagram_shown', { kind: 'lesson', session_id: 's1' }, { cell_id: 'c1', diagram_id: 'd1' });
    expect(e).toMatchObject({ kind: 'diagram_shown', session_id: 's1' });
    expect(e).not.toHaveProperty('id');
    expect(e).not.toHaveProperty('diagram_role');
  });

  it('posts nothing in a review session', () => {
    const post = vi.fn();
    diagramEvent('diagram_drawn', { kind: 'review', session_id: 's1' }, { cell_id: 'c1', diagram_id: 'd1' }, post);
    expect(post).not.toHaveBeenCalled();
  });
});

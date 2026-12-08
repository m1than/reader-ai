// WEB-NOTEBOOK FR-NOTEBOOK-17 and FR-NOTEBOOK-1 (b) (ADR-0047 Rework row 6): the diagram slot after an explain or tradeoff
// cell that names a diagram, and the source render without the diagram's fence. The slot's role is the open body's
// `diagram_roles` entry (WEB-SESSION FR-SESSION-16); a review session and a session without roles give `worked`.
import type { Outcome } from '../diagram/diff';
import type { LearnerEvent } from '../session/events';

/** The source of an explain or tradeoff cell without its `mermaid reader-diagram` fences (the diagram renders in the slot). */
export const sourceWithoutDiagramFences = (source: string): string => source.replace(/```mermaid reader-diagram\n[\s\S]*?```/g, '');

/** WEB-SESSION's server outcome as GraphAnswer's Outcome (learner/grading.py grade_graph; VEC-DIAGRAM-3). */
export const graphOutcome = (server: 'correct' | 'wrong' | 'skipped'): Outcome => (server === 'wrong' ? 'incorrect' : server);

export interface SlotCell {
  kind: string;
  metadata?: { reader?: { diagram?: { id?: string } } } | undefined;
}

export function DiagramSlot({
  cell,
  roles,
  sessionId,
  post: _post,
}: {
  cell: SlotCell;
  roles: Record<string, string> | null;
  sessionId: string | null;
  post: (event: LearnerEvent) => void;
}) {
  const id = cell.metadata?.reader?.diagram?.id;
  if ((cell.kind !== 'explain' && cell.kind !== 'tradeoff') || id === undefined) return null;
  // A review session (no session id here) and a session without roles render every diagram as `worked`.
  const role = sessionId === null ? 'worked' : (roles?.[id] ?? 'worked');
  return <div data-testid="diagram-slot" data-diagram={id} data-role={role} className="diagram-slot" />;
}

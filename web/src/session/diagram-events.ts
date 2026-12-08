// WEB-SESSION FR-SESSION-16: a diagram's role in a session, and its events. A diagram renders in the role the open body's
// `diagram_roles` gives it, `worked` when the map is absent or does not list it. Diagram events (no id; the server derives
// it) are sent in lesson sessions only: SRV-LEARNER refuses both kinds in a review session.
import { buildEvent, type LearnerEvent } from './events';

export const diagramRole = (body: { diagram_roles?: Record<string, string> | null }, diagramId: string): string =>
  body.diagram_roles?.[diagramId] ?? 'worked';

export type DiagramKind = 'diagram_shown' | 'diagram_drawn';

/** The event of a diagram in a lesson session, or null in a review session (nothing is posted there). */
export const diagramEvent = (
  kind: DiagramKind,
  session: { kind: 'lesson' | 'review'; session_id: string },
  fields: { cell_id: string; diagram_id: string },
  post?: (event: LearnerEvent) => void,
): LearnerEvent | null => {
  if (session.kind !== 'lesson') return null;
  const event = buildEvent(kind, { session_id: session.session_id, cell_id: fields.cell_id, diagram_id: fields.diagram_id });
  post?.(event);
  return event;
};

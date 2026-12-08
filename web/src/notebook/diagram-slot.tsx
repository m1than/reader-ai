// WEB-NOTEBOOK FR-NOTEBOOK-17 and FR-NOTEBOOK-1 (b) (ADR-0047 Rework row 6): the diagram slot after an explain or tradeoff
// cell that names a diagram, and the source render without the diagram's fence. The slot's role is the open body's
// `diagram_roles` entry (WEB-SESSION FR-SESSION-16); a review session and a session without roles give `worked`.
import type { Outcome } from '../diagram/diff';
import { DiagramView } from '../diagram/DiagramView';
import type { Post } from '../diagram/events';
import { ROLES, type Lang, type Role } from '../diagram/spec';
import type { LearnerEvent, PostReply } from '../session/events';

/** The source of an explain or tradeoff cell without its `mermaid reader-diagram` fences (the diagram renders in the slot). */
export const sourceWithoutDiagramFences = (source: string): string => source.replace(/```mermaid reader-diagram\n[\s\S]*?```/g, '');

/** WEB-SESSION's server outcome as GraphAnswer's Outcome (learner/grading.py grade_graph; VEC-DIAGRAM-3). */
export const graphOutcome = (server: 'correct' | 'wrong' | 'skipped'): Outcome => (server === 'wrong' ? 'incorrect' : server);

/** The cell's kind and the diagram id it names (`metadata.reader.diagram`, a string; cell.schema.json). */
export interface SlotCell {
  kind: string;
  diagram: string | undefined;
}

/** The notebook's `metadata.reader.diagrams` entry with this id (a WEB-DIAGRAM spec; the view validates it), if any. */
export const specOf = (specs: readonly unknown[], id: string): unknown => specs.find((s) => (s as { id?: unknown } | null)?.id === id);

/** WEB-DIAGRAM's Post over WEB-SESSION's poster: the poster's queue does the retries, so any reply but a failure is final. */
export const diagramPost =
  (post: (event: LearnerEvent) => Promise<PostReply>): Post =>
  async (_path, body) => {
    const reply = await post((body as { events: LearnerEvent[] }).events[0]!);
    return new Response(null, { status: reply.status === 'failed' ? 503 : 200 });
  };

/** The lesson's content language as WEB-DIAGRAM's Lang. */
export const diagramLang = (lang: string): Lang => (lang === 'ru' ? 'ru' : 'en');

/** The diagram after an explain or tradeoff cell that names one (FR-NOTEBOOK-17). Its role is the open body's entry for
 * the diagram; a review session (no session id here) and a session without roles, or without the entry, render `worked`. */
export function DiagramSlot({
  cellId,
  cell,
  specs,
  lang,
  roles,
  sessionId,
  post,
}: {
  cellId: string;
  cell: SlotCell;
  specs: readonly unknown[];
  lang: Lang;
  roles: Record<string, string> | null;
  sessionId: string | null;
  post: (event: LearnerEvent) => Promise<PostReply>;
}) {
  const id = cell.diagram;
  if ((cell.kind !== 'explain' && cell.kind !== 'tradeoff') || id === undefined) return null;
  const spec = specOf(specs, id);
  if (spec === undefined) return null;
  const listed = sessionId === null ? undefined : roles?.[id];
  const role: Role = listed !== undefined && (ROLES as readonly string[]).includes(listed) ? (listed as Role) : 'worked';
  return <DiagramView spec={spec} role={role} lang={lang} cellId={cellId} sessionId={sessionId} post={diagramPost(post)} />;
}

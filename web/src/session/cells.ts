// WEB-SESSION: the cells of one revision as the module reads them (kind, graded items, a recall cell's face), from a
// revision's notebook.
import type { GradedItem } from '../notebook/answer-controls';
import type { RevisionBody, RevisionItem } from './api';

export interface Cell {
  cell_id: string;
  kind: string;
  items: { item_id: string; type: string }[];
}

const cellIdOf = (c: RevisionBody['cells'][number]): string => c.cell_id ?? c.id ?? '';
const itemIdOf = (i: RevisionItem): string => i.item_id ?? i.id ?? '';

/** A recall cell's front and back (WEB-NOTEBOOK FR-NOTEBOOK-10 reads them from the cell's `metadata.reader`). */
export const faceOf = (body: RevisionBody, cellId: string): { front: string; back: string } | null => {
  const cell = body.cells.find((c) => cellIdOf(c) === cellId);
  const reader = cell?.metadata?.reader as { front?: unknown; back?: unknown } | undefined;
  return typeof reader?.front === 'string' && typeof reader.back === 'string' ? { front: reader.front, back: reader.back } : null;
};

/** One graded item as the answer control renders it (its answer's type, options and key; the key stays in the control
 * until the attempt, INV-NOTEBOOK-4). */
export const gradedOf = (raw: RevisionItem): GradedItem | null => {
  const type = raw.answer?.type;
  if (type !== 'choice' && type !== 'number' && type !== 'exact' && type !== 'self') return null;
  const answer = raw.answer ?? {};
  const key = answer.key ?? answer.values?.[0];
  return {
    item_id: itemIdOf(raw),
    type,
    text: raw.text ?? '',
    ...(answer.options ? { options: answer.options } : {}),
    ...(answer.correct !== undefined ? { correct: answer.correct } : {}),
    ...(key !== undefined ? { key } : {}),
  };
};

export const itemOf = (body: RevisionBody, cellId: string, itemId: string): GradedItem | null => {
  const raw = rawItemOf(body, cellId, itemId);
  return raw ? gradedOf(raw) : null;
};

/** The item as the revision holds it (a graph item is not a GradedItem). */
export const rawItemOf = (body: RevisionBody, cellId: string, itemId: string): RevisionItem | undefined => {
  const cell = body.cells.find((c) => cellIdOf(c) === cellId);
  return cell?.metadata?.reader?.items?.find((i) => itemIdOf(i) === itemId);
};

/** The notebook's `metadata.reader.diagrams` (WEB-NOTEBOOK FR-NOTEBOOK-17): the specs a graph item names. */
export const diagramsOf = (body: RevisionBody): readonly unknown[] => {
  const d = body.metadata?.reader?.diagrams;
  return Array.isArray(d) ? d : [];
};

/** The answer type of one item as its revision holds it (`graph` included), or undefined when the item is not there. */
export const typeOf = (body: RevisionBody, cellId: string, itemId: string): string | undefined => {
  const cell = body.cells.find((c) => cellIdOf(c) === cellId);
  const raw = cell?.metadata?.reader?.items?.find((i) => itemIdOf(i) === itemId);
  return raw?.answer?.type;
};

export const cellsOf = (body: RevisionBody): Cell[] =>
  body.cells.map((c) => ({
    cell_id: cellIdOf(c),
    kind: c.metadata?.reader?.kind ?? '',
    items: (c.metadata?.reader?.items ?? []).map((i) => ({ item_id: itemIdOf(i), type: i.answer?.type ?? '' })),
  }));

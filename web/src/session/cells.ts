// WEB-SESSION: the cells of one revision as the module reads them (kind and graded items), from a revision's notebook.
import type { RevisionBody } from './api';

export interface Cell {
  cell_id: string;
  kind: string;
  items: { item_id: string; type: string }[];
}

/** A recall cell's front and back (WEB-NOTEBOOK FR-NOTEBOOK-10 reads them from the cell's `metadata.reader`). */
export const faceOf = (body: RevisionBody, cellId: string): { front: string; back: string } | null => {
  const cell = body.cells.find((c) => (c.cell_id ?? c.id) === cellId);
  const reader = cell?.metadata?.reader as { front?: unknown; back?: unknown } | undefined;
  return typeof reader?.front === 'string' && typeof reader.back === 'string' ? { front: reader.front, back: reader.back } : null;
};

export const cellsOf = (body: RevisionBody): Cell[] =>
  body.cells.map((c) => ({
    cell_id: c.cell_id ?? c.id ?? '',
    kind: c.metadata?.reader?.kind ?? '',
    items: (c.metadata?.reader?.items ?? []).map((i) => ({ item_id: i.item_id ?? i.id ?? '', type: i.type ?? '' })),
  }));

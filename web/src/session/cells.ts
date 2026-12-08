// WEB-SESSION: the cells of one revision as the module reads them (kind and graded items), from a revision's notebook.
import type { RevisionBody } from './api';

export interface Cell {
  cell_id: string;
  kind: string;
  items: { item_id: string; type: string }[];
}

export const cellsOf = (body: RevisionBody): Cell[] =>
  body.cells.map((c) => ({
    cell_id: c.cell_id ?? c.id ?? '',
    kind: c.metadata?.reader?.kind ?? '',
    items: (c.metadata?.reader?.items ?? []).map((i) => ({ item_id: i.item_id ?? i.id ?? '', type: i.type ?? '' })),
  }));

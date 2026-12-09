// WEB-SESSION FR-SESSION-5: the resume pointer (browser storage, ids only) and the fallback target of the home's resume.
import type { LessonRow } from './api';
import type { Cell } from './cells';

export interface Pointer {
  course_id: string;
  lesson_id: string;
  cell_id: string;
}

/** What the resume control opens: a lab to run, a choice item to answer, or the lesson's top (no cell). */
export type Target = 'lab' | 'choice' | 'none';

export interface ResumeTarget {
  source: 'pointer' | 'fallback' | 'none';
  lesson_id: string | null;
  cell_id: string | null;
  item_id: string | null;
  target: Target;
}

export const pointerKey = (owner: string): string => `reader.session.resume.${owner}`;

const isPointer = (v: unknown): v is Pointer => {
  if (typeof v !== 'object' || v === null) return false;
  const p = v as Record<string, unknown>;
  return typeof p.course_id === 'string' && typeof p.lesson_id === 'string' && typeof p.cell_id === 'string';
};

export const readPointer = (owner: string): Pointer | null => {
  try {
    const raw = localStorage.getItem(pointerKey(owner));
    if (raw === null) return null;
    const value: unknown = JSON.parse(raw);
    return isPointer(value) ? { course_id: value.course_id, lesson_id: value.lesson_id, cell_id: value.cell_id } : null;
  } catch {
    return null;
  }
};

export const writePointer = (owner: string, pointer: Pointer): void => {
  localStorage.setItem(pointerKey(owner), JSON.stringify({ course_id: pointer.course_id, lesson_id: pointer.lesson_id, cell_id: pointer.cell_id }));
};

/** The first lab cell; else the first cell with a choice item (its item); else no cell. */
export const pickCell = (cells: readonly Cell[]): { cell_id: string | null; item_id: string | null; target: Target } => {
  const lab = cells.find((c) => c.kind === 'lab');
  if (lab) return { cell_id: lab.cell_id, item_id: null, target: 'lab' };
  for (const cell of cells) {
    const choice = cell.items.find((i) => i.type === 'choice');
    if (choice) return { cell_id: cell.cell_id, item_id: choice.item_id, target: 'choice' };
  }
  return { cell_id: null, item_id: null, target: 'none' };
};

/** The target of a pointer's own cell (the same rules as pickCell, for one cell). */
export const targetOfCell = (cell: Cell): { item_id: string | null; target: Target } => {
  if (cell.kind === 'lab') return { item_id: null, target: 'lab' };
  const choice = cell.items.find((i) => i.type === 'choice');
  return choice ? { item_id: choice.item_id, target: 'choice' } : { item_id: null, target: 'none' };
};

/** The lesson the fallback opens: the first published lesson of the course in ordinal order that is neither done nor
 * skipped, else its first published lesson (FR-SESSION-5). */
export const pickLesson = (lessons: readonly LessonRow[], courseId?: string): LessonRow | null => {
  const published = lessons
    .filter((l) => l.latest_sha256 !== null && (courseId === undefined || l.course_id === courseId))
    .sort((a, b) => a.ordinal - b.ordinal);
  return published.find((l) => !l.done && !l.skipped) ?? published[0] ?? null;
};

/** The resume target: the pointer when its cell is in the pointer's lesson cells, else the fallback. `lessons` absent
 * gives no lesson and source `fallback`; present with no published lesson gives source `none`. */
export const chooseResumeTarget = (input: {
  pointer: Pointer | null;
  cells?: readonly Cell[];
  lessons?: readonly LessonRow[];
  course_id?: string;
  /** A target the caller has already chosen for the fallback (used as it is when the pointer does not hold). */
  fallback?: ResumeTarget | null;
}): ResumeTarget => {
  const cells = input.cells ?? [];
  const own = input.pointer ? cells.find((c) => c.cell_id === input.pointer!.cell_id) : undefined;
  if (input.pointer && own) {
    const { item_id, target } = targetOfCell(own);
    return { source: 'pointer', lesson_id: input.pointer.lesson_id, cell_id: own.cell_id, item_id, target };
  }
  if (input.fallback) return { ...input.fallback, source: 'fallback' };
  const lesson = input.lessons ? pickLesson(input.lessons, input.course_id) : null;
  const pick = pickCell(cells);
  const source = input.lessons !== undefined && lesson === null ? 'none' : 'fallback';
  return { source, lesson_id: lesson?.lesson_id ?? null, cell_id: pick.cell_id, item_id: pick.item_id, target: pick.target };
};

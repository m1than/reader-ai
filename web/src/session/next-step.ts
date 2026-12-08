// WEB-SESSION FR-SESSION-4: the home's one next step, a pure function of the course's plan, its offered review routes,
// the resume pointer, the lessons and the cells of their current revisions. Rules, first match wins: recall, review,
// resume, none. Courses: the pointer's course while it has a published lesson, else the lowest course_position among
// the courses with one (ties by course_id).
import type { CardRow, HabitPlan, LessonRow, RouteRow } from './api';
import type { Cell } from './cells';
import { pickCell, pickLesson, targetOfCell, type Pointer, type Target } from './resume';

export interface MinutesLine {
  minutes: number;
  two_minute: boolean;
}

export type Step =
  | { kind: 'recall'; course_id: string | null; card_cell_id: string; lesson_id: string; card: CardRow; minutes_line: MinutesLine | null }
  | { kind: 'review'; course_id: string | null; route_id: string; route: RouteRow; minutes_line: MinutesLine | null }
  | {
      kind: 'resume';
      course_id: string;
      source: 'pointer' | 'fallback';
      lesson_id: string;
      cell_id: string | null;
      item_id: string | null;
      target: Target;
      minutes_line: MinutesLine | null;
    }
  | { kind: 'none'; course_id: null; import_link: boolean; link?: '/import'; minutes_line: null };

export interface NextStepInput {
  plan: HabitPlan;
  /** GET /api/learner/routes, as its body or its list. */
  routes: { routes: RouteRow[] } | readonly RouteRow[];
  /** GET /api/lessons, as its body or its list. */
  lessons: { lessons: LessonRow[] } | readonly LessonRow[];
  pointer: Pointer | null;
  /** The cells of each revision the lessons' latest revisions hold, by sha256. */
  revision_cells?: Record<string, readonly Cell[]>;
  /** The role of the signed-in user; `me` (the identity the shell holds) gives it when `role` is absent. */
  role?: string | undefined;
  me?: { role?: string } | null | undefined;
}

/** A list given as the route's body (`{key: [...]}`) or as the list itself. */
const listOf = <T>(x: unknown, key: string): readonly T[] => {
  if (Array.isArray(x)) return x as T[];
  const inner = x && typeof x === 'object' ? (x as Record<string, unknown>)[key] : undefined;
  return Array.isArray(inner) ? (inner as T[]) : [];
};

const minutesLine = (plan: HabitPlan): MinutesLine | null =>
  plan.minutes === null || plan.minutes === undefined ? null : { minutes: plan.minutes, two_minute: plan.plan === 'two_minute' };

const position = (l: LessonRow): number => l.course_position ?? Number.MAX_SAFE_INTEGER;

/** The home's course: the pointer's course while it has a published lesson, else the lowest course_position among the
 * courses with one (ties by course_id); null when no course has a published lesson. */
export const courseOf = (lessons: readonly LessonRow[], pointer: Pointer | null): string | null => {
  const published = lessons.filter((l) => l.latest_sha256 !== null);
  if (pointer && published.some((l) => l.course_id === pointer.course_id)) return pointer.course_id;
  const byPosition = [...published].sort((a, b) => position(a) - position(b) || a.course_id.localeCompare(b.course_id));
  return byPosition[0]?.course_id ?? null;
};

export const nextStep = (input: NextStepInput): Step => {
  const lessons = listOf<LessonRow>(input.lessons, 'lessons');
  const published = lessons.filter((l) => l.latest_sha256 !== null);
  const pointer = input.pointer;
  const courseId = courseOf(lessons, pointer);
  const plan = input.plan;
  const line = minutesLine(plan);

  if (courseId === null) {
    const role = input.role ?? input.me?.role ?? 'learner';
    return role === 'owner'
      ? { kind: 'none', course_id: null, import_link: true, link: '/import', minutes_line: null }
      : { kind: 'none', course_id: null, import_link: false, minutes_line: null };
  }

  if (plan.entry.kind === 'recall' && plan.entry.card) {
    const card = plan.entry.card;
    return { kind: 'recall', course_id: courseId, card_cell_id: card.cell_id, lesson_id: card.lesson_id, card, minutes_line: line };
  }

  const routes = listOf<RouteRow>(input.routes, 'routes');
  const first = routes[0];
  if (first) return { kind: 'review', course_id: courseId, route_id: first.id, route: first, minutes_line: line };

  const courseLessons = published.filter((l) => l.course_id === courseId);
  const cellsOf = (sha: string | null): readonly Cell[] => (sha === null ? [] : (input.revision_cells?.[sha] ?? []));
  if (pointer && pointer.course_id === courseId) {
    const own = courseLessons.find((l) => l.lesson_id === pointer.lesson_id);
    const cell = own ? cellsOf(own.latest_sha256).find((c) => c.cell_id === pointer.cell_id) : undefined;
    if (own && cell) {
      const { item_id, target } = targetOfCell(cell);
      return { kind: 'resume', course_id: courseId, source: 'pointer', lesson_id: own.lesson_id, cell_id: cell.cell_id, item_id, target, minutes_line: line };
    }
  }
  const lesson = pickLesson(courseLessons);
  const pick = pickCell(cellsOf(lesson?.latest_sha256 ?? null));
  return {
    kind: 'resume',
    course_id: courseId,
    source: 'fallback',
    lesson_id: lesson?.lesson_id ?? '',
    cell_id: pick.cell_id,
    item_id: pick.item_id,
    target: pick.target,
    minutes_line: line,
  };
};

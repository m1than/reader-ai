// WEB-SESSION FR-SESSION-4: the course a view studies (the home, the recall deck, the review route, the progress page):
// the pointer's course while it has a published lesson, else the first course with one (courseOf).
import { useQuery } from '@tanstack/react-query';
import { useServices } from '../app/context';
import { queries } from '../app/queries';
import * as sapi from './api';
import type { LessonRow } from './api';
import { courseOf } from './next-step';
import { readPointer, type Pointer } from './resume';
import { setTransport, setUnauthorizedHandler } from './api';

/** The module's calls go through the shell's fetch and sign-in hook (WEB-UI `http`), as every other client of the app. */
export function useSessionTransport(): void {
  const { http } = useServices();
  if (http) {
    setTransport(http.fetch);
    setUnauthorizedHandler(http.onUnauthorized);
  }
}

export interface CourseState {
  /** False while the lessons or the signed-in user are loading. */
  ready: boolean;
  courseId: string | null;
  pointer: Pointer | null;
  lessons: LessonRow[];
  role: string | undefined;
}

export function useCourse(): CourseState {
  const { api } = useServices();
  const me = useQuery(queries(api).me());
  const lessons = useQuery({ queryKey: ['session', 'lessons'], queryFn: sapi.getLessons, enabled: me.isSuccess });
  const owner = me.data?.id ?? null;
  const pointer = owner === null ? null : readPointer(owner);
  const list: LessonRow[] = lessons.data?.lessons ?? [];
  return {
    ready: lessons.isSuccess,
    courseId: lessons.isSuccess ? courseOf(list, pointer) : null,
    pointer,
    lessons: list,
    role: me.data?.role,
  };
}

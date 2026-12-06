// Flags in the plan view and the "not needed" lever (SRV-GOAL FR-GOAL-31; ADR-0046 D4, D7). One goal read per course
// per page load, under the course key every goal write invalidates; a 404, an error or no current goal shows nothing.
import './goal.css';
import { useQuery } from '@tanstack/react-query';
import type { Current } from './api';
import { courseKey, useGoalApi, useGoalT, useLanguage } from './hooks';

/** The goal page query of a course (shared with GoalPage, so both read once). */
export const useGoalPage = (courseId: string, enabled = true) => {
  const api = useGoalApi();
  const language = useLanguage();
  return useQuery({
    queryKey: [...courseKey(courseId), language],
    queryFn: () => api.page(courseId, language),
    enabled,
    retry: false,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
};

/** The current goal of a course, or null (no goal, 404, error, loading). */
export const useCourseGoal = (courseId: string, enabled = true): Current | null => {
  const page = useGoalPage(courseId, enabled);
  return page.data?.current ?? null;
};

export function LessonFlag({ courseId, lessonId }: { courseId: string; lessonId: string }) {
  const t = useGoalT();
  const goal = useCourseGoal(courseId);
  if (!goal) return null;
  if (goal.focus_lessons.includes(lessonId)) return <span className="chip goal-flag">{t('flag.focus')}</span>;
  if (goal.skip_lessons.includes(lessonId)) return <span className="chip goal-flag">{t('flag.not_needed')}</span>;
  return null;
}

export function NotNeededLever({ courseId, fits }: { courseId: string; fits: boolean }) {
  const t = useGoalT();
  const goal = useCourseGoal(courseId, !fits);
  const n = goal?.skip_lessons.length ?? 0;
  if (fits || n === 0) return null;
  return (
    <p className="goal-lever">
      <span>{t('lever.text', { count: n, n: String(n) })}</span>{' '}
      <a href={`/courses/${encodeURIComponent(courseId)}/goal`}>{t('lever.link')}</a>
    </p>
  );
}

// Shared helpers of SRV-GOAL's web revision: the client built from the shell's fetch (FR-GOAL-25), the translator, the
// code catalogue, and the course query key every goal write invalidates (FR-GOAL-31).
import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { useMemo } from 'react';
import { ApiError } from '../app/api';
import { useServices } from '../app/context';
import { useLocale, useT, type T } from '../ui/i18n';
import { createGoalApi, type GoalApi, type Language } from './api';
import en from './messages.en';

export type GoalT = T<typeof en>;
export const useGoalT = (): GoalT => useT('goal', en);

/** The goal client from the shell's `http` (the same fetch and 401 hook as the app's api). */
export const useGoalApi = (): GoalApi => {
  const { http } = useServices();
  return useMemo(() => createGoalApi(http ?? { fetch: (...a) => fetch(...a), onUnauthorized: () => undefined }), [http]);
};

/** The interface language as the goal routes take it. */
export const useLanguage = (): Language => (useLocale().lang === 'ru' ? 'ru' : 'en');

export const codeOf = (e: unknown): string => (e instanceof ApiError ? e.code : 'network');

const CODES = Object.keys(en)
  .filter((k) => k.startsWith('code.'))
  .map((k) => k.slice('code.'.length));

/** The catalogue's message for a code, else the generic one (no server text is shown). */
export const message = (code: string, t: GoalT): string => (CODES.includes(code) ? t.maybe(`code.${code}`) : t('code.unknown'));

/** FR-GOAL-31: the prefix of every query that holds a course's goal page. */
export const courseKey = (courseId: string) => ['goal', 'course', courseId] as const;

export const invalidateCourse = (client: QueryClient, courseId: string | undefined) =>
  courseId ? client.invalidateQueries({ queryKey: courseKey(courseId) }) : Promise.resolve();

export const useInvalidateCourse = () => {
  const client = useQueryClient();
  return (courseId: string | undefined) => invalidateCourse(client, courseId);
};

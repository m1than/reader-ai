// WEB-UI FR-UI-13 as revised by WEB-SESSION: an owner with no lessons and no material lands on /import (a history replace).
// The home (`/`) decides this before it renders its step, so the decision lives with the home's lazy chunk.
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from '@tanstack/react-router';
import { useEffect } from 'react';
import { useServices } from '../app/context';
import { queries } from '../app/queries';
import type { LessonRow } from './api';

/** True while the owner's first-run decision is open; the redirect runs when the owner has no lesson and no material. */
export function useFirstRun(lessons: readonly LessonRow[] | undefined): boolean {
  const { api, plan } = useServices();
  const me = useQuery(queries(api).me());
  const navigate = useNavigate();
  const owner = me.data?.role === 'owner';
  const materials = useQuery({
    queryKey: ['plan', 'materials'],
    queryFn: () => plan!.materials(),
    enabled: owner && plan !== undefined && lessons !== undefined && lessons.length === 0,
  });
  const empty = materials.isSuccess && materials.data.materials.length === 0;
  useEffect(() => {
    if (empty) void navigate({ to: '/import', replace: true });
  }, [empty, navigate]);
  if (me.isPending) return true;
  if (!owner) return false;
  if (lessons === undefined) return true;
  if (lessons.length > 0) return false;
  return materials.isPending;
}

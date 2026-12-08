// /courses/$courseId/sectors (WEB-UI FR-UI-38): the G1 review screen, a lazy chunk for the owner. It builds its client
// from the shell's fetch and 401 hook (Services.http), so the authoring schemas stay out of the initial chunk.
import { useMemo } from 'react';
import { NotFound } from '../../app/NotFound';
import { useServices } from '../../app/context';
import { createAuthoringPort } from '../api';
import { SectorsReview } from './SectorsReview';

export function SectorsPage({ courseId }: { courseId: string }) {
  const { http } = useServices();
  if (!http) throw new Error('Services.http is not provided');
  const port = useMemo(() => createAuthoringPort(http), [http]);
  return <SectorsReview key={courseId} courseId={courseId} port={port} notFound={<NotFound />} />;
}

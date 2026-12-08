// /compiles/$runId/review (WEB-UI FR-UI-38): the G2 review screen, a lazy chunk for the owner. The same client as the G1
// page (Services.http); the screen renders inside the shell's main#content.
import { useMemo } from 'react';
import { NotFound } from '../../app/NotFound';
import { useServices } from '../../app/context';
import { createAuthoringPort } from '../api';
import { LessonReview } from './LessonReview';

export function ReviewPage({ runId }: { runId: string }) {
  const { http } = useServices();
  if (!http) throw new Error('Services.http is not provided');
  const port = useMemo(() => createAuthoringPort(http), [http]);
  // LessonReview's states are pages of their own (the not-found view included), as SectorsPage's are.
  return <LessonReview key={runId} runId={runId} port={port} notFound={<NotFound />} />;
}

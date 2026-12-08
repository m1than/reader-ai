// WEB-SESSION: the study pages of the session module, one lazy chunk for the routes of WEB-UI's session revision (the home,
// the recall deck, habit setup, progress and the review route). The router renders one of them by name.
import { useParams } from '@tanstack/react-router';
import { NotFound } from '../app/NotFound';
import { HabitPage } from './HabitSetup';
import { SessionHome } from './Home';
import { useSessionTransport } from './course';
import { ProgressPage } from './Progress';
import { RecallPage } from './Recall';
import { ReviewPage } from './Review';

export type SessionPageName = 'home' | 'recall' | 'habit' | 'progress' | 'review';

// SRV-LEARNER's route id: 64 lowercase hex digits. Any other id renders not-found, with no request.
const ROUTE_ID = /^[0-9a-f]{64}$/;

export function SessionPages({ page }: { page: SessionPageName }) {
  useSessionTransport();
  const { routeId = '' } = useParams({ strict: false }) as { routeId?: string };
  if (page === 'recall') return <RecallPage />;
  if (page === 'habit') return <HabitPage />;
  if (page === 'progress') return <ProgressPage />;
  if (page === 'review') return ROUTE_ID.test(routeId) ? <ReviewPage routeId={routeId} /> : <NotFound />;
  return <SessionHome />;
}

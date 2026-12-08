// WEB-SESSION: the study pages of the session module, one lazy chunk for the routes of WEB-UI's session revision (the home,
// the recall deck, habit setup, progress and the review route). The router renders one of them by name.
import { useParams } from '@tanstack/react-router';
import { NotFound } from '../app/NotFound';
import { useServices } from '../app/context';
import { HabitPage } from './HabitSetup';
import { SessionHome } from './Home';
import { setTransport, setUnauthorizedHandler } from './api';
import { ProgressPage } from './Progress';
import { RecallPage } from './Recall';
import { ReviewPage } from './Review';

export type SessionPageName = 'home' | 'recall' | 'habit' | 'progress' | 'review';

// SRV-LEARNER's route id: 64 lowercase hex digits. Any other id renders not-found, with no request.
const ROUTE_ID = /^[0-9a-f]{64}$/;

export function SessionPages({ page }: { page: SessionPageName }) {
  // The module's calls go through the shell's fetch and sign-in hook (WEB-UI `http`), as every other client of the app.
  const { http } = useServices();
  const { routeId = '' } = useParams({ strict: false }) as { routeId?: string };
  if (http) {
    setTransport(http.fetch);
    setUnauthorizedHandler(http.onUnauthorized);
  }
  if (page === 'recall') return <RecallPage />;
  if (page === 'habit') return <HabitPage />;
  if (page === 'progress') return <ProgressPage />;
  if (page === 'review') return ROUTE_ID.test(routeId) ? <ReviewPage routeId={routeId} /> : <NotFound />;
  return <SessionHome />;
}

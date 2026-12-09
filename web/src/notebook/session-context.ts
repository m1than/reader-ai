// WEB-NOTEBOOK FR-NOTEBOOK-13, -16 and -17: the lesson view's session. The open body (null outside a lesson session) and the
// poster of WEB-SESSION (FR-SESSION-3) that its answer controls, lab runs and diagram events post through.
import { createContext } from 'react';
import type { SessionBody } from '../session/api';
import type { LearnerEvent, PostReply } from '../session/events';

export interface LessonSessionState {
  session: SessionBody | null;
  postEvent: (event: LearnerEvent) => Promise<PostReply>;
  /** A lab run in the session writes the resume pointer to the cell (WEB-SESSION FR-SESSION-5). */
  onLabRun?: ((cellId: string) => void) | undefined;
}

export const LessonSessionContext = createContext<LessonSessionState>({
  session: null,
  postEvent: async () => ({ status: 'failed' }),
});

// WEB-NOTEBOOK FR-NOTEBOOK-13, -16 and -17: the lesson view's session. The open body (null outside a lesson session) and the
// poster of WEB-SESSION (FR-SESSION-3) that its answer controls, lab runs and diagram events post through.
import { createContext } from 'react';
import type { SessionBody } from '../session/api';
import type { LearnerEvent, PostReply } from '../session/events';

export interface LessonSessionState {
  session: SessionBody | null;
  postEvent: (event: LearnerEvent) => Promise<PostReply>;
}

export const LessonSessionContext = createContext<LessonSessionState>({
  session: null,
  postEvent: async () => ({ status: 'failed' }),
});

// WEB-SESSION FR-SESSION-14: the first study action of a session posts its habit entry. The module's one poster is wrapped
// here: an accepted `recall_rating`, `lab_run`, or `answer` with an outcome other than `skipped` is a study action; the
// count and the window are read when the action starts (the mark), the course comes from the session's lesson.
import * as sapi from './api';
import type { LearnerEvent, Poster, PostResult } from './events';
import { firstAction, setEntryPost } from './first-action';

// The entry's `id` is a version-4 uuid. 201 and 200 are success; 409 `entry_conflict` and 404 `session_unknown` are not
// shown, and neither is any other failure (the measurement never interrupts the learner).
setEntryPost(async (entry) => {
  await sapi.postEntry({ id: crypto.randomUUID(), ...entry });
});

const lessonOfSession = new Map<string, string>();
// Every session the module opens or ends passes through api.ts: a lesson is remembered by its session, and an end restarts the window.
sapi.observeSessions({
  opened: (body) => void lessonOfSession.set(body.session_id, body.lesson_id),
  ending: () => firstAction.endSession(),
});

let courses: Promise<Map<string, string>> | null = null;
const courseOf = async (lessonId: string): Promise<string | null> => {
  courses ??= sapi
    .getLessons()
    .then((r) => new Map(r.lessons.map((l) => [l.lesson_id, l.course_id] as const)))
    .catch(() => {
      courses = null;
      return new Map<string, string>();
    });
  return (await courses).get(lessonId) ?? null;
};

export const isStudyAction = (event: LearnerEvent, result: PostResult): boolean =>
  (result.status === 'inserted' || result.status === 'duplicate') &&
  (event.kind === 'recall_rating' || event.kind === 'lab_run' || (event.kind === 'answer' && result.outcome !== 'skipped'));

const seen = new Set<string>();

/** Wraps a poster: the first study action of each session posts the habit entry. */
export const withStudyAction = (base: Poster): Poster => ({
  async post(event) {
    const mark = firstAction.mark();
    const result = await base.post(event);
    if (isStudyAction(event, result) && !seen.has(event.session_id)) {
      seen.add(event.session_id);
      const lesson = lessonOfSession.get(event.session_id);
      const course = lesson === undefined ? null : await courseOf(lesson);
      if (course !== null) firstAction.studyAction({ session_id: event.session_id, course_id: course }, mark);
    }
    return result;
  },
});

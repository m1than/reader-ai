// WEB-SESSION FR-SESSION-3 and FR-SESSION-15: the module's one poster, with its one queue (retries of 503 and network
// failures, same body). Every learner event of the session goes through it: the home, the deck, the review view, the
// lesson view's answer controls and lab runs, and WEB-DIAGRAM's diagram events.
import { postEvents, type EventResult } from './api';
import { createPoster, type Poster } from './events';
import { createQueue, type QueuedEvent } from './queue';
import { withRenewal } from './renew';
import { renewSession, statused } from './session';
import { withStudyAction } from './study-action';

const queue = createQueue({ send: (event) => statused(postEvents)({ events: [event] }) });

// A post refused session_ended opens a new session for the view that held it (FR-SESSION-3); the posts after go into it.
// The first study action of a session posts its habit entry (FR-SESSION-14), from the session the post was accepted into.
export const poster: Poster = withRenewal(
  withStudyAction(
    createPoster({
      api: {
        postEvents: (body) => queue.enqueue(body.events[0] as QueuedEvent),
      },
    }),
  ),
  renewSession,
);

/** Posts not yet sent (WEB-SESSION FR-SESSION-15: the page warns before unload while any post is unsent). */
export const unsentPosts = (): number => queue.unsent();

/** Resolves once every post so far has its final result (FR-SESSION-10: Close sends the queue before the end call). */
export const flushPosts = (): Promise<void> => queue.flush();

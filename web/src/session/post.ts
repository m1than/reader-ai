// WEB-SESSION FR-SESSION-3 and FR-SESSION-15: the module's one poster, with its one queue (retries of 503 and network
// failures, same body). Every learner event of the session goes through it: the home, the deck, the review view, the
// lesson view's answer controls and lab runs, and WEB-DIAGRAM's diagram events.
import { postEvents, type EventResult } from './api';
import { createPoster, type Poster } from './events';
import { createQueue, type QueuedEvent } from './queue';
import { statused } from './session';

const queue = createQueue({ send: (event) => statused(postEvents)({ events: [event] }) });

export const poster: Poster = createPoster({
  api: {
    postEvents: (body) => queue.enqueue(body.events[0] as QueuedEvent),
  },
});

/** Posts not yet sent (WEB-SESSION FR-SESSION-15: the page warns before unload while any post is unsent). */
export const unsentPosts = (): number => queue.unsent();

/** Resolves once every post so far has its final result (FR-SESSION-10: Close sends the queue before the end call). */
export const flushPosts = (): Promise<void> => queue.flush();

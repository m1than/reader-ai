// WEB-SESSION FR-SESSION-17: the session's English copy (the area `session`, static in its own chunk). Flat keys are
// read through useT. `errors` (the texts by code, FR-SESSION-15, read by errorText) is not enumerable, so the catalogue
// checks of WEB-UI (FR-UI-30: every value a message, plural categories by locale) see only the flat keys.
import { ERROR_CODES } from './codes';

const flat: Readonly<Record<string, string>> = {
  // recall (FR-SESSION-6, FR-SESSION-7)
  'recall.title': 'Recall',
  'recall.region': 'Recall card',
  'recall.show': 'Show answer',
  'recall.rate': 'Rate this card',
  'recall.rating.again': 'Again',
  'recall.rating.hard': 'Hard',
  'recall.rating.good': 'Good',
  'recall.rating.easy': 'Easy',
  'recall.rated': 'Rated {rating}.',
  'recall.counts': 'Due: {due}. Reviewed today: {reviewed}.',
  'recall.empty': 'No card is due today.',
  'recall.next_due': 'The next card is due on {date}.',
  'recall.done_for_now': 'Nothing more is due this time.',
  // home (FR-SESSION-4, FR-SESSION-5)
  'home.region': 'Next step',
  'home.loading': 'Loading your next step',
  'home.step.recall': 'A recall card is due.',
  'home.step.review': 'Review: {title}',
  'home.step.resume': 'Pick up where you left off',
  'home.step.none': 'No lesson is published yet.',
  'home.step.none.owner': 'Import a material to make the first lesson.',
  'home.button.recall': 'Start recall',
  'home.button.review': 'Start review',
  'home.button.resume': 'Resume',
  'home.button.import': 'Go to import',
  'home.minutes': '{minutes} minutes',
  'home.two_minute': 'Two-minute version, {minutes} minutes',
  'home.secondary': 'Other study pages',
  'home.link.recall': 'Recall',
  'home.link.progress': 'Progress',
  'home.link.habit': 'Habit',
  'home.link.lessons': 'Lessons',
  'error.session_unknown': 'This study session has ended or is unknown. Start again from the lesson.',
  'error.session_ended': 'This session has ended. Your next answer starts a new one.',
  'error.session_full': 'This session has too many actions. Close it and start a new one.',
  'error.item_unknown': 'This item is no longer in this lesson, so it is skipped.',
  'error.lesson_unknown': 'This lesson is not available.',
  'error.route_unknown': 'This review is no longer offered.',
  'error.statement_unknown': 'This statement is no longer available.',
  'error.detail_too_large': 'That answer is too long to send.',
  'error.event_invalid': 'That action could not be recorded.',
  'error.body_invalid': 'Check the highlighted fields and try again.',
  'error.too_many_events': 'Too many actions at once. Try again.',
  'error.course_invalid': 'This course is not valid.',
  'error.days_invalid': 'That period is not valid.',
  'error.course_unknown': 'There is no course here.',
  'error.generic': 'Something went wrong. Try again.',
};

const en: Readonly<Record<string, string>> & { readonly errors: Readonly<Record<string, string>> } = Object.defineProperty(
  { ...flat },
  'errors',
  { value: Object.fromEntries([...ERROR_CODES, 'generic'].map((code) => [code, flat[`error.${code}`] ?? ''])), enumerable: false },
) as Readonly<Record<string, string>> & { readonly errors: Readonly<Record<string, string>> };

export default en;

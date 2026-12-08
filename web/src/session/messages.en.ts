// WEB-SESSION FR-SESSION-17: the session's English copy (the area `session`, static in its own chunk). Flat keys are
// read through useT. `errors` (the texts by code, FR-SESSION-15, read by errorText) is not enumerable, so the catalogue
// checks of WEB-UI (FR-UI-30: every value a message, plural categories by locale) see only the flat keys.
import { ERROR_CODES } from './codes';

const flat: Readonly<Record<string, string>> = {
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

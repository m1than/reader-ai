// WEB-SESSION FR-SESSION-15: the refusal codes the module shows, each with a catalogue text (FR-SESSION-17). A code
// outside this list shows the generic text. Kept free of imports so the catalogues can list the codes.
export const ERROR_CODES = [
  'session_unknown',
  'session_ended',
  'session_full',
  'item_unknown',
  'lesson_unknown',
  'route_unknown',
  'statement_unknown',
  'detail_too_large',
  'event_invalid',
  'body_invalid',
  'too_many_events',
  'course_invalid',
  'days_invalid',
  'course_unknown',
] as const;

export type ErrorCode = (typeof ERROR_CODES)[number];

/** The catalogue key of a code's text ("error.<code>"); a code outside ERROR_CODES uses "error.generic". */
export const errorKey = (code: string): string => (ERROR_CODES.includes(code as ErrorCode) ? `error.${code}` : 'error.generic');

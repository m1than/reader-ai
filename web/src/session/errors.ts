// WEB-SESSION FR-SESSION-15 and FR-SESSION-17: the text of a refusal code. The English catalogue is the default.
import en from './messages.en';

export { ERROR_CODES, errorKey, type ErrorCode } from './codes';

/** The text of a code in a catalogue (English by default); an unknown code gets the generic text. */
export const errorText = (code: string, catalogue: { readonly errors: Readonly<Record<string, string>> } = en): string =>
  catalogue.errors[code] ?? catalogue.errors.generic ?? '';

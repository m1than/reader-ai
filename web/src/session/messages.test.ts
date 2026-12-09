// @trace FR-SESSION-17
import { describe, expect, it } from 'vitest';
import en from './messages.en';
import ru from './messages.ru';
import { ERROR_CODES } from './errors';

// Red: the session catalogues (FR-SESSION-17). Both languages have the same keys, and every error code has an entry.
describe('session copy (FR-SESSION-17)', () => {
  it('both catalogues have the same keys', () => {
    expect(Object.keys(ru).sort()).toEqual(Object.keys(en).sort());
  });

  it('every code of FR-SESSION-15 has an entry in both catalogues', () => {
    for (const code of ERROR_CODES) {
      expect(en.errors[code], `en ${code}`).toBeTypeOf('string');
      expect(ru.errors[code], `ru ${code}`).toBeTypeOf('string');
    }
  });
});

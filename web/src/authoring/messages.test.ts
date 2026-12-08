// @trace FR-AUTHORING-13 VEC-AUTHORING-2
// The copy catalogues (WEB-AUTHORING FR-AUTHORING-13): en and ru have the same keys; a plural message carries exactly
// the locale's Intl.PluralRules categories; every code of VEC-AUTHORING-2 has its message in both languages.
import { describe, expect, it } from 'vitest';
import { PLURAL_CATEGORIES } from '../ui/i18n';
import { readYaml } from '../app/testing/fixtures';
import en from './messages.en';
import ru from './messages.ru';

type Code = { code: string };
const CODES = readYaml<{ codes: Code[] }>('spec/fixtures/WEB-AUTHORING/codes.yaml').codes.map((c) => c.code);

// The same objects, viewed with string keys (Green note 2026-12-08 in WEB-AUTHORING.yaml, fix 1).
const enAt: Readonly<Record<string, unknown>> = en;
const ruAt: Readonly<Record<string, unknown>> = ru;

describe('the en and ru catalogues', () => {
  it('have the same keys', () => {
    expect(Object.keys(ru).sort()).toEqual(Object.keys(en).sort());
  });

  it('give every plural message exactly its locale categories', () => {
    for (const [key, message] of Object.entries(en)) {
      if (typeof message === 'string') continue;
      expect(Object.keys(message).sort(), key).toEqual([...PLURAL_CATEGORIES.en].sort());
    }
    for (const [key, message] of Object.entries(ru)) {
      if (typeof message === 'string') continue;
      expect(Object.keys(message).sort(), key).toEqual([...PLURAL_CATEGORIES.ru].sort());
    }
  });

  it('carry a message in both languages for every VEC-AUTHORING-2 code', () => {
    for (const code of CODES) {
      const key = `code.${code}`;
      expect(typeof enAt[key], key).toBe('string');
      expect(typeof ruAt[key], key).toBe('string');
    }
  });
});

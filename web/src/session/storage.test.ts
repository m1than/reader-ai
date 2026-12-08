// @trace INV-SESSION-4
import { beforeEach, describe, expect, it } from 'vitest';
import { FOCUS_KEY, setFocus } from './focus';
import { writePointer } from './resume';

// Red: INV-SESSION-4. localStorage holds from this module only the two keys of FR-SESSION-5 and FR-SESSION-11; no answer,
// rating, statement, card or notebook text is stored there or in sessionStorage.
const OWNER = '99999999-9999-4999-8999-999999999999';
const ALLOWED = new Set([`reader.session.resume.${OWNER}`, FOCUS_KEY]);

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe('session storage (INV-SESSION-4)', () => {
  it('after the flows that write storage, only the allowed keys exist and hold ids or a boolean only', () => {
    writePointer(OWNER, { course_id: 'c1', lesson_id: 'l1', cell_id: 'lab-1' });
    setFocus(true);
    const keys = Object.keys(localStorage);
    expect(keys.every((k) => ALLOWED.has(k))).toBe(true);
    expect(localStorage.getItem(FOCUS_KEY)).toBe('true');
    expect(sessionStorage.length).toBe(0);
  });

  it('the stored pointer carries no answer, rating, statement or notebook text', () => {
    writePointer(OWNER, { course_id: 'c1', lesson_id: 'l1', cell_id: 'lab-1' });
    const value = localStorage.getItem(`reader.session.resume.${OWNER}`) ?? '';
    expect(value).not.toMatch(/answer|rating|statement|source|print/i);
  });
});

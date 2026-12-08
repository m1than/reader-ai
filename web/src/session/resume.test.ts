// @trace FR-SESSION-5
import { beforeEach, describe, expect, it } from 'vitest';
import { chooseResumeTarget, readPointer, writePointer } from './resume';

// Red: the resume pointer (localStorage, ids only) and the fallback target of FR-SESSION-5.
const OWNER = '99999999-9999-4999-8999-999999999999';
const KEY = `reader.session.resume.${OWNER}`;

beforeEach(() => localStorage.clear());

describe('resume pointer (FR-SESSION-5)', () => {
  it('stores {course_id, lesson_id, cell_id} under the owner key, ids only', () => {
    writePointer(OWNER, { course_id: 'c1', lesson_id: 'l1', cell_id: 'lab-1' });
    expect(JSON.parse(localStorage.getItem(KEY)!)).toEqual({ course_id: 'c1', lesson_id: 'l1', cell_id: 'lab-1' });
    expect(readPointer(OWNER)).toEqual({ course_id: 'c1', lesson_id: 'l1', cell_id: 'lab-1' });
  });

  it('a stale cell (not in the current revision) falls back to the fallback target', () => {
    const cells = [{ cell_id: 'intro', kind: 'explain', items: [] }];
    expect(chooseResumeTarget({ pointer: { course_id: 'c1', lesson_id: 'l1', cell_id: 'gone' }, cells, fallback: null })).toMatchObject({ source: 'fallback' });
  });

  it('the fallback lesson skips done and skipped lessons, else the first published one', () => {
    const lessons = [
      { lesson_id: 'l1', course_id: 'c1', ordinal: 1, latest_sha256: 'a', done: true, skipped: false },
      { lesson_id: 'l2', course_id: 'c1', ordinal: 2, latest_sha256: 'b', done: false, skipped: true },
      { lesson_id: 'l3', course_id: 'c1', ordinal: 3, latest_sha256: 'c', done: false, skipped: false },
    ];
    expect(chooseResumeTarget({ pointer: null, lessons, course_id: 'c1' })).toMatchObject({ lesson_id: 'l3' });
  });

  it('the target cell is the first lab, else the first choice item, else no cell', () => {
    const withLab = [{ cell_id: 'check', kind: 'check', items: [{ item_id: 'q', type: 'choice' }] }, { cell_id: 'lab', kind: 'lab', items: [] }];
    expect(chooseResumeTarget({ pointer: null, cells: withLab })).toMatchObject({ cell_id: 'lab' });
    const choiceOnly = [{ cell_id: 'check', kind: 'check', items: [{ item_id: 'q', type: 'choice' }] }];
    expect(chooseResumeTarget({ pointer: null, cells: choiceOnly })).toMatchObject({ cell_id: 'check' });
    expect(chooseResumeTarget({ pointer: null, cells: [{ cell_id: 'x', kind: 'explain', items: [] }] })).toMatchObject({ cell_id: null });
  });

  it('a course without a published lesson has no pointer target', () => {
    expect(chooseResumeTarget({ pointer: { course_id: 'c9', lesson_id: 'l9', cell_id: 'lab' }, lessons: [], course_id: 'c9' })).toMatchObject({ source: 'none' });
  });
});

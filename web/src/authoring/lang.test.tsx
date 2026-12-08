// @trace FR-AUTHORING-13
// Language and formatting (WEB-AUTHORING FR-AUTHORING-13; WEB-UI FR-UI-32): a Russian sector title inside the English
// screen carries lang="ru" on its own element; the chrome keeps the page language; costs come from Intl.
import { cleanup, render, screen } from '@testing-library/react';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { SectorsReview } from './sectors/SectorsReview';
import { fakePort, member, proposal } from './testkit';

afterEach(cleanup);

const RU_TITLE = 'Вводный урок по циклам';
const RU_SECTOR = 'Основы циклов';
const APPROVED_AT = '2026-12-07T10:00:00Z';

describe('language of the parts (FR-AUTHORING-13)', () => {
  it('a Russian lesson title in the English UI has lang="ru" on its element', async () => {
    const port = fakePort({
      sectors: async () => ({
        approved: null,
        proposals: [proposal({ sectors: [{ id: 'a', title: 'A', lessons: ['L01'] }] })],
        lessons: [member('L01', 'w01', RU_TITLE)],
      }),
    });
    render(<SectorsReview courseId="c-fixture" port={port} />);
    await screen.findByText('No approved sectors yet');
    const titled = screen.getByText(RU_TITLE);
    expect(titled.getAttribute('lang') ?? titled.closest('[lang]')?.getAttribute('lang')).toBe('ru');
  });

  it('the chrome keeps the page language, not ru', async () => {
    const port = fakePort({ sectors: async () => ({ approved: null, proposals: [proposal()], lessons: [member('L01', 'w01', RU_TITLE)] }) });
    render(<SectorsReview courseId="c-fixture" port={port} />);
    const heading = await screen.findByRole('heading', { name: 'Proposed sectors' });
    expect(heading.closest('[lang="ru"]')).toBeNull();
  });

  it('a Russian sector title in the approved view has lang="ru" on its heading', async () => {
    const approved = { version: 1, sectors: [{ id: 'basics', title: RU_SECTOR, lessons: ['L01'] }], approved_at: APPROVED_AT };
    const port = fakePort({ sectors: async () => ({ approved, proposals: [], lessons: [member('L01', 'w01', 'Intro')] }) });
    render(<SectorsReview courseId="c-fixture" port={port} />);
    const heading = await screen.findByRole('heading', { name: RU_SECTOR });
    expect(heading.getAttribute('lang')).toBe('ru');
  });

  it('the approval date is formatted by Intl.DateTimeFormat in the page locale (FR-AUTHORING-2, -13)', async () => {
    const approved = { version: 1, sectors: [], approved_at: APPROVED_AT };
    const port = fakePort({ sectors: async () => ({ approved, proposals: [], lessons: [] }) });
    render(<SectorsReview courseId="c-fixture" port={port} />);
    const expected = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium' }).format(new Date(APPROVED_AT));
    expect(await screen.findByText(`Approved ${expected}`)).toBeTruthy();
  });

  it('no HTML string is built from data: no file under web/src/authoring uses the raw HTML sink prop', () => {
    const sources = (dir: string): string[] =>
      readdirSync(dir, { withFileTypes: true }).flatMap((entry) =>
        entry.isDirectory() ? sources(join(dir, entry.name)) : /\.tsx?$/.test(entry.name) ? [readFileSync(join(dir, entry.name), 'utf8')] : [],
      );
    const banned = ['dangerously', 'SetInnerHTML'].join(''); // split, so this file does not match itself
    expect(sources(__dirname).filter((text) => text.includes(banned))).toEqual([]);
  });

  it('a proposal cost is formatted by Intl.NumberFormat in the page locale', async () => {
    const port = fakePort({ sectors: async () => ({ approved: null, proposals: [proposal({ cost_usd: '0.21' })], lessons: [] }) });
    render(<SectorsReview courseId="c-fixture" port={port} />);
    const expected = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(0.21);
    expect(await screen.findByText(new RegExp(expected.replace('$', '\\$')))).toBeTruthy();
  });
});

// @trace FR-KBUI-9 INV-KBUI-5
// WEB-KB's book pages (FR-KBUI-9): the picker of imported books, and a book turned around with its marks, page forms,
// missing concepts and indent. The role check is the route layer's (WEB-UI FR-UI-37), so these tests run as the owner.
import { cleanup, screen, within } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { fx, json, mount, pageOf, type Reply } from './knowledge-testkit';

afterEach(cleanup);

const MATERIAL = fx().material as string;
const picker = () => pageOf(() => import('./BookPages'), 'BookPickerPage');
const bookPage = () => pageOf(() => import('./BookPages'), 'BookPage');
const turnedRoute = (body: unknown = fx().turned): Record<string, Reply> => ({
  [`GET /api/kb/turned?material=${MATERIAL}`]: () => json(200, body),
});

describe('the picker (FR-KBUI-9)', () => {
  it('lists the imported books in the order received, each with its title and page count, and no other material', async () => {
    const page = await mount(await picker(), {}, { 'GET /api/materials': () => json(200, fx().materials) });
    expect(await screen.findByRole('heading', { level: 1, name: 'Your books' })).toBeTruthy();
    const items = within(screen.getByRole('list', { name: 'Books' })).getAllByRole('listitem');
    expect(items).toHaveLength(1);
    expect(within(items[0]!).getByRole('link', { name: 'Книга о кошельках' }).getAttribute('href')).toBe(`/knowledge/book/${MATERIAL}`);
    expect(within(items[0]!).getByText('412 pages')).toBeTruthy();
    expect(screen.queryByText('notes.pdf')).toBeNull();
    expect(page.gets().map((c) => c.url)).toEqual(['/api/materials']);
  });

  it('says "Page count unknown" for a null page count, and "No imported books yet." for an empty picker', async () => {
    const body = structuredClone(fx().materials);
    body.materials[0].page_count = null;
    await mount(await picker(), {}, { 'GET /api/materials': () => json(200, body) });
    expect(await screen.findByText('Page count unknown')).toBeTruthy();
    cleanup();
    await mount(await picker(), {}, { 'GET /api/materials': () => json(200, { materials: [], inbox_retained_bytes: 0 }) });
    expect(await screen.findByText('No imported books yet.')).toBeTruthy();
  });
});

describe('a book turned around (FR-KBUI-9)', () => {
  it('sends one GET for the 64-hex material and shows the heading, the registry version and the sections in order', async () => {
    const page = await mount(await bookPage(), { material: MATERIAL }, turnedRoute());
    expect(await screen.findByRole('heading', { level: 1, name: 'Your book turned around' })).toBeTruthy();
    expect(screen.getByText('Each section of the book in reading order, with what your knowledge map says about it.')).toBeTruthy();
    expect(screen.getByText('Registry version 4')).toBeTruthy();
    const rows = within(screen.getByRole('list', { name: 'Sections' })).getAllByRole('listitem');
    expect(rows.map((r) => r.querySelector('[data-section-title]')?.textContent)).toEqual(fx().turned.sections.map((s: { title: string }) => s.title));
    expect(page.gets().map((c) => c.url)).toEqual([`/api/kb/turned?material=${MATERIAL}`]);
  });

  it('names each of the five marks in words', async () => {
    await mount(await bookPage(), { material: MATERIAL }, turnedRoute());
    for (const words of ['Nothing yet', 'Concepts to add', 'Known already: skim it', 'Read another sector first', 'Read in depth']) {
      expect((await screen.findAllByText(words)).length).toBeGreaterThan(0);
    }
  });

  it('gives the three page forms, and "No page" for a null page range', async () => {
    await mount(await bookPage(), { material: MATERIAL }, turnedRoute());
    expect(await screen.findByText('Pages 1 to 20')).toBeTruthy();
    expect(screen.getByText('Page 3')).toBeTruthy();
    expect(screen.getByText('No page')).toBeTruthy();
  });

  it('counts findings with the plural form', async () => {
    await mount(await bookPage(), { material: MATERIAL }, turnedRoute());
    expect(await screen.findByText('3 findings')).toBeTruthy();
    // Two sections hold one finding (1.1 Seeds and 1.3 Scripts): the count is checked in the section it belongs to.
    const seeds = screen.getByText('1.1 Seeds').closest('li') as HTMLElement;
    expect(within(seeds).getByText('1 finding')).toBeTruthy();
  });

  it('shows each missing concept with its linked sectors in order, or "not in your map yet" when it has none', async () => {
    await mount(await bookPage(), { material: MATERIAL }, turnedRoute());
    const needs = await screen.findByText('con:extended-keys needs:');
    const links = within(needs.closest('li') as HTMLElement).getAllByRole('link');
    expect(links.map((a) => a.textContent)).toEqual(['bitcoin/wallets/hd', 'cryptography']);
    expect(screen.getByText('con:elliptic-curves needs: not in your map yet')).toBeTruthy();
  });

  it('has a kb.css rule that pads each indent level 1 to 5 by a spacing step (the attribute alone indents nothing)', () => {
    const css = readFileSync(join(process.cwd(), 'src/kb/kb.css'), 'utf8');
    for (const level of [1, 2, 3, 4, 5]) {
      expect(css).toMatch(new RegExp(`\\.kb-row\\[data-indent=['"]${level}['"]\\]\\s*\\{[^}]*padding-inline-start`));
    }
  });

  it('indents each level by one step, clamped at five (level 9 as level 6)', async () => {
    await mount(await bookPage(), { material: MATERIAL }, turnedRoute());
    const rows = within(await screen.findByRole('list', { name: 'Sections' })).getAllByRole('listitem');
    expect(rows[0]!.getAttribute('data-indent')).toBe('0');
    expect(rows[1]!.getAttribute('data-indent')).toBe('1');
    expect(rows[5]!.getAttribute('data-indent')).toBe('5');
  });

  it('shows the empty outline and the 404 text', async () => {
    await mount(await bookPage(), { material: MATERIAL }, turnedRoute(fx().turned_empty));
    expect(await screen.findByText('This book has no outline.')).toBeTruthy();
    cleanup();
    await mount(await bookPage(), { material: MATERIAL }, { [`GET /api/kb/turned?material=${MATERIAL}`]: () => json(404, { error: 'not_found' }) });
    expect(await screen.findByText('This book has no active pack.')).toBeTruthy();
  });

  it('shows the generic message and a Retry for an unknown mark, never the server text (FR-KBUI-12)', async () => {
    const body = structuredClone(fx().turned);
    body.sections[0].mark = 'mystery <b>x</b>';
    await mount(await bookPage(), { material: MATERIAL }, turnedRoute(body));
    expect(await screen.findByText('Something went wrong. Try again.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
    expect(screen.queryByText(/mystery/)).toBeNull();
  });

  it('shows the book load error text', async () => {
    await mount(await bookPage(), { material: MATERIAL }, { [`GET /api/kb/turned?material=${MATERIAL}`]: () => json(500, { error: 'x' }) });
    expect(await screen.findByText('The book could not be loaded.')).toBeTruthy();
  });
});

describe('the material id (FR-KBUI-9, INV-KBUI-5)', () => {
  it.each([
    ['upper-case hex', MATERIAL.toUpperCase()],
    ['63 characters', MATERIAL.slice(1)],
    ['65 characters', `${MATERIAL}0`],
    ['a numeric-looking value', '1e5'],
  ])('sends no request for %s and shows the page’s own text', async (_, material) => {
    const page = await mount(await bookPage(), { material }, {});
    expect(await screen.findByText('This book could not be found.')).toBeTruthy();
    expect(page.kb()).toEqual([]);
  });
});

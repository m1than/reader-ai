// @trace FR-KBUI-5 FR-KBUI-6 FR-KBUI-11 INV-KBUI-5
// WEB-KB's sector map and sector page (FR-KBUI-5, FR-KBUI-6) and the local nav of the knowledge pages (FR-KBUI-11).
// Each test mounts the page as the shell does, over the VEC-KBUI-2 bodies of web/src/kb/knowledge-testkit.tsx.
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { fx, json, mount, pageOf } from './knowledge-testkit';

afterEach(cleanup);

const sectorsPage = () => pageOf(() => import('./SectorsPage'), 'SectorsPage');
const sectorPage = () => pageOf(() => import('./SectorPage'), 'SectorPage');
const neverEnds = () => new Promise<Response>(() => undefined);

describe('the sector map (FR-KBUI-5)', () => {
  it('lists the top level in the order received, with its counts and an Open link per sector', async () => {
    const page = await mount(await sectorsPage(), {}, { 'GET /api/kb/sectors': () => json(200, fx().sectors_top) });
    expect(await screen.findByRole('heading', { level: 1, name: 'Your knowledge map' })).toBeTruthy();
    expect(screen.getByText('Sectors group your findings by topic. Open a sector to see its findings.')).toBeTruthy();
    const rows = within(screen.getByRole('list', { name: 'Sectors' })).getAllByRole('listitem');
    expect(rows).toHaveLength(3);
    expect(within(rows[0]!).getByText('Bitcoin')).toBeTruthy();
    expect(within(rows[0]!).getByText('2 subsections')).toBeTruthy();
    expect(within(rows[0]!).getByText('5 findings')).toBeTruthy();
    expect(within(rows[0]!).getByRole('link', { name: 'Open Bitcoin' }).getAttribute('href')).toBe('/knowledge/sectors/bitcoin');
    expect(within(rows[2]!).queryByRole('button', { name: /Show subsections/ })).toBeNull();
    expect(page.gets().map((c) => c.url)).toEqual(['/api/kb/sectors']);
  });

  it('nests the children once per expansion and sends nothing on collapse or re-expansion', async () => {
    const page = await mount(
      await sectorsPage(),
      {},
      {
        'GET /api/kb/sectors': () => json(200, fx().sectors_top),
        'GET /api/kb/sectors?parent=bitcoin': () => json(200, fx().sectors_children),
      },
    );
    const toggle = await screen.findByRole('button', { name: 'Show subsections of Bitcoin' });
    fireEvent.click(toggle);
    expect(await screen.findByText('Wallets')).toBeTruthy();
    expect(toggle.getAttribute('aria-expanded')).toBe('true');
    fireEvent.click(toggle);
    expect(toggle.getAttribute('aria-expanded')).toBe('false');
    fireEvent.click(toggle);
    await screen.findByText('Wallets');
    expect(page.gets().map((c) => c.url)).toEqual(['/api/kb/sectors', '/api/kb/sectors?parent=bitcoin']);
    expect(page.posts()).toEqual([]);
  });

  it('shows the empty, loading, error and Retry states', async () => {
    await mount(await sectorsPage(), {}, { 'GET /api/kb/sectors': () => json(200, fx().sectors_empty) });
    expect(await screen.findByText('No sectors yet. Findings you review add topics here.')).toBeTruthy();
    cleanup();

    await mount(await sectorsPage(), {}, { 'GET /api/kb/sectors': neverEnds });
    expect(screen.getByRole('status').textContent).toContain('Loading sectors');
    cleanup();

    let attempt = 0;
    const retry = await mount(
      await sectorsPage(),
      {},
      { 'GET /api/kb/sectors': () => (attempt++ === 0 ? json(500, { error: 'boom' }) : json(200, fx().sectors_top)) },
    );
    expect(await screen.findByText('The sectors could not be loaded.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Your knowledge map' })).toBeTruthy();
    expect(retry.gets().map((c) => c.url)).toEqual(['/api/kb/sectors', '/api/kb/sectors']);
  });

  it('shows a child-level 404 in its row with its own Retry, not the page message', async () => {
    const page = await mount(
      await sectorsPage(),
      {},
      {
        'GET /api/kb/sectors': () => json(200, fx().sectors_top),
        'GET /api/kb/sectors?parent=bitcoin': () => json(404, { error: 'sector_not_found' }),
      },
    );
    fireEvent.click(await screen.findByRole('button', { name: 'Show subsections of Bitcoin' }));
    const row = (await screen.findByText('The sectors could not be loaded.')).closest('li') as HTMLElement;
    expect(within(row).getByRole('button', { name: 'Retry' })).toBeTruthy();
    expect(screen.getByRole('heading', { level: 1, name: 'Your knowledge map' })).toBeTruthy();
    expect(page.gets().map((c) => c.url)).toContain('/api/kb/sectors?parent=bitcoin');
  });

  it('counts subsections and findings at 0, 1, 2 and 5 in English', async () => {
    const counts = [0, 1, 2, 5].map((n) => ({ id: `s${n}`, title: `S${n}`, origin: 'user', children: n, findings: n }));
    await mount(await sectorsPage(), {}, { 'GET /api/kb/sectors': () => json(200, { sectors: counts }) });
    const rows = within(await screen.findByRole('list', { name: 'Sectors' })).getAllByRole('listitem');
    expect(within(rows[0]!).getByText('0 subsections')).toBeTruthy();
    expect(within(rows[0]!).getByText('0 findings')).toBeTruthy();
    expect(within(rows[1]!).getByText('1 subsection')).toBeTruthy();
    expect(within(rows[1]!).getByText('1 finding')).toBeTruthy();
    expect(within(rows[2]!).getByText('2 subsections')).toBeTruthy();
    expect(within(rows[3]!).getByText('5 subsections')).toBeTruthy();
    expect(within(rows[3]!).getByText('5 findings')).toBeTruthy();
  });
});

describe('the sector page (FR-KBUI-6)', () => {
  it.each([
    ['a', '/api/kb/sector?id=a'],
    ['a/b', '/api/kb/sector?id=a%2Fb'],
    ['a/b/c', '/api/kb/sector?id=a%2Fb%2Fc'],
    ['2024', '/api/kb/sector?id=2024'],
    ['true', '/api/kb/sector?id=true'],
    ['null', '/api/kb/sector?id=null'],
    ['1e5', '/api/kb/sector?id=1e5'],
  ])('sends one request for the id %s, as the same characters', async (id, url) => {
    const page = await mount(await sectorPage(), { id }, { [`GET ${url}`]: () => json(200, fx().sector_empty) });
    await waitFor(() => expect(page.gets().map((c) => c.url)).toEqual([url]));
  });

  it.each(['A', 'a'.repeat(97), 'a/b/c/d', '', 'a//b', 'a/'])('sends no request for the splat %j and shows the page’s own text', async (id) => {
    const page = await mount(await sectorPage(), { id }, {});
    expect(await screen.findByText('This sector could not be found.')).toBeTruthy();
    expect(page.kb()).toEqual([]);
  });

  it('names the origin in fixed words', async () => {
    const f = fx();
    const cases: [string, string][] = [
      ['taxonomy', 'From your course plan'],
      ['finding', 'From your findings'],
      ['user', 'Added by you'],
    ];
    for (const [origin, words] of cases) {
      await mount(await sectorPage(), { id: 'x' }, { 'GET /api/kb/sector?id=x': () => json(200, { ...f.sector_empty, id: 'x', origin }) });
      expect(await screen.findByText(words)).toBeTruthy();
      cleanup();
    }
  });

  it('shows the breadcrumb of a/b/c: the map, each ancestor as a link, then the current title', async () => {
    const body = { ...fx().sector_empty, id: 'a/b/c', title: 'Cee', parent: 'a/b' };
    await mount(await sectorPage(), { id: 'a/b/c' }, { 'GET /api/kb/sector?id=a%2Fb%2Fc': () => json(200, body) });
    const crumbs = within(await screen.findByRole('navigation', { name: 'Breadcrumb' }));
    const items = crumbs.getAllByRole('listitem');
    expect(items.map((li) => li.textContent)).toEqual(['Knowledge map', 'a', 'a/b', 'Cee']);
    expect(crumbs.getByRole('link', { name: 'Knowledge map' }).getAttribute('href')).toBe('/knowledge');
    expect(crumbs.getByRole('link', { name: 'a' }).getAttribute('href')).toBe('/knowledge/sectors/a');
    expect(crumbs.getByRole('link', { name: 'a/b' }).getAttribute('href')).toBe('/knowledge/sectors/a/b');
    expect(crumbs.getByText('Cee').getAttribute('aria-current')).toBe('page');
  });

  it('shows each finding row with its kind, body, state, time and Open link', async () => {
    await mount(await sectorPage(), { id: 'bitcoin/wallets/hd' }, { 'GET /api/kb/sector?id=bitcoin%2Fwallets%2Fhd': () => json(200, fx().sector) });
    const list = within(await screen.findByRole('list', { name: 'Findings' }));
    const row = list.getAllByRole('listitem')[0] as HTMLElement;
    expect(within(row).getByText('Definition')).toBeTruthy();
    expect(within(row).getByText(fx().sector.findings[0].body)).toBeTruthy();
    expect(within(row).getByText('Active')).toBeTruthy();
    expect(row.querySelector('time')?.getAttribute('datetime')).toBe('2026-12-03T10:00:00+00:00');
    expect(within(row).getByRole('link', { name: 'Open definition finding' }).getAttribute('href')).toMatch(/^\/knowledge\/findings\//);
    expect(screen.queryByText(/^Showing /)).toBeNull();
  });

  it('shows "Showing 200 of 230 findings" for a sector whose total is above the rows sent', async () => {
    const f = fx();
    const rows = Array.from({ length: 200 }, (_, i) => ({ ...f.sector.findings[0], id: `00000000-0000-4000-8000-${String(i).padStart(12, '0')}` }));
    await mount(await sectorPage(), { id: 'bitcoin' }, { 'GET /api/kb/sector?id=bitcoin': () => json(200, { ...f.sector, id: 'bitcoin', findings: rows, findings_total: 230 }) });
    expect(await screen.findByText('Showing 200 of 230 findings')).toBeTruthy();
    expect(within(screen.getByRole('list', { name: 'Findings' })).getAllByRole('listitem')).toHaveLength(200);
  });

  it('says a sector with no findings has none, and shows the 404 text for an unknown sector', async () => {
    await mount(await sectorPage(), { id: 'my-notes' }, { 'GET /api/kb/sector?id=my-notes': () => json(200, fx().sector_empty) });
    expect(await screen.findByText('No findings in this sector yet.')).toBeTruthy();
    cleanup();
    await mount(await sectorPage(), { id: 'gone' }, { 'GET /api/kb/sector?id=gone': () => json(404, { error: 'sector_not_found' }) });
    expect(await screen.findByText('This sector could not be found.')).toBeTruthy();
  });
});

describe('the local nav (FR-KBUI-11)', () => {
  it('gives the owner Map, Review, Book and Concepts to review, with aria-current on the current page', async () => {
    await mount(await sectorsPage(), {}, { 'GET /api/kb/sectors': () => json(200, fx().sectors_empty) }, 'owner');
    const nav = within(await screen.findByRole('navigation', { name: 'Knowledge' }));
    expect(nav.getAllByRole('link').map((a) => a.textContent)).toEqual(['Map', 'Review', 'Book', 'Concepts to review']);
    expect(nav.getByRole('link', { name: 'Concepts to review' }).getAttribute('href')).toBe('/concepts');
    expect(nav.getByRole('link', { name: 'Map' }).getAttribute('aria-current')).toBe('page');
    expect(nav.getByRole('link', { name: 'Review' }).getAttribute('aria-current')).toBeNull();
  });

  it('gives a learner Map and Review only', async () => {
    await mount(await sectorsPage(), {}, { 'GET /api/kb/sectors': () => json(200, fx().sectors_empty) }, 'learner');
    const nav = within(await screen.findByRole('navigation', { name: 'Knowledge' }));
    expect(nav.getAllByRole('link').map((a) => a.textContent)).toEqual(['Map', 'Review']);
  });
});

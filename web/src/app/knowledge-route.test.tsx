// @trace FR-UI-37
// WEB-UI FR-UI-37: the six lazy knowledge routes mount WEB-KB's pages (FR-KBUI-5..9) with the raw ids, the book routes
// are not-found for a learner without a request, the header entry is for every role, and the first render sends no
// knowledge-base request. The pages' own behaviour is WEB-KB's tests (web/src/kb/*.test.tsx).
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { load } from './testing/load';

const owner = { id: '0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10', handle: 'ivan', role: 'owner', display_name: 'Ivan', consent: { evaluation: true, tuning: false } };
const learner = { ...owner, handle: 'lc-1a2b', role: 'learner', display_name: 'Анна' };
const MATERIAL = '3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b';
const FINDING = '1b2c3d4e-5f60-4a7b-8c9d-0e1f2a3b4c5d';

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

type Fx = Record<string, any>;
const fixture = async (): Promise<Fx> => {
  const { readJson } = await import('./testing/fixtures');
  return readJson<Fx>('spec/fixtures/WEB-KB/knowledge.json');
};

const mount = async (path: string, routes: Record<string, () => Response>, me: unknown = owner) => {
  const { AppRoot } = await load(() => import('./AppRoot'));
  expect(AppRoot).toBeTypeOf('function');
  const urls: string[] = [];
  const navigateAway = vi.fn();
  const fetchFn = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    urls.push(url);
    if (url === '/api/me') return me === 401 ? json(401, { error: 'unauthenticated' }) : json(200, me);
    const handler = routes[url];
    return handler ? handler() : json(404, { error: 'not_found' });
  });
  await act(async () => {
    render(<AppRoot initialPath={path} fetch={fetchFn as unknown as typeof fetch} navigateAway={navigateAway} />);
  });
  return { urls, navigateAway };
};

afterEach(() => cleanup());

describe('the six lazy routes (FR-UI-37)', () => {
  it('mounts each WEB-KB page for the owner, in one main#content', async () => {
    const f = await fixture();
    const cases: [string, Record<string, () => Response>, RegExp][] = [
      ['/knowledge', { '/api/kb/sectors': () => json(200, f.sectors_empty) }, /Your knowledge map/],
      ['/knowledge/sectors/my-notes', { '/api/kb/sector?id=my-notes': () => json(200, f.sector_empty) }, /My notes/],
      [`/knowledge/findings/${FINDING}`, { [`/api/kb/findings/${FINDING}`]: () => json(200, f.finding) }, /Definition/],
      ['/knowledge/review', { '/api/kb/review': () => json(200, f.review_empty) }, /Findings to review/],
      ['/knowledge/book', { '/api/materials': () => json(200, f.materials) }, /Your books/],
      [`/knowledge/book/${MATERIAL}`, { [`/api/kb/turned?material=${MATERIAL}`]: () => json(200, f.turned) }, /Your book turned around/],
    ];
    for (const [path, routes, heading] of cases) {
      await mount(path, routes);
      expect(await screen.findByRole('heading', { name: heading })).toBeTruthy();
      expect(document.querySelectorAll('main#content')).toHaveLength(1);
      cleanup();
    }
  });

  it('mounts the four account-wide pages for a learner, and the two book routes are not-found with no book request', async () => {
    const f = await fixture();
    const cases: [string, Record<string, () => Response>, RegExp][] = [
      ['/knowledge', { '/api/kb/sectors': () => json(200, f.sectors_empty) }, /Your knowledge map/],
      ['/knowledge/sectors/my-notes', { '/api/kb/sector?id=my-notes': () => json(200, f.sector_empty) }, /My notes/],
      [`/knowledge/findings/${FINDING}`, { [`/api/kb/findings/${FINDING}`]: () => json(200, f.finding) }, /Definition/],
      ['/knowledge/review', { '/api/kb/review': () => json(200, f.review_empty) }, /Findings to review/],
    ];
    for (const [path, routes, heading] of cases) {
      await mount(path, routes, learner);
      expect(await screen.findByRole('heading', { name: heading })).toBeTruthy();
      expect(document.querySelectorAll('main#content')).toHaveLength(1);
      cleanup();
    }
    for (const path of ['/knowledge/book', `/knowledge/book/${MATERIAL}`]) {
      const page = await mount(path, {}, learner);
      await waitFor(() => expect(screen.getByText(/not found/i)).toBeTruthy());
      expect(page.urls.filter((u) => u === '/api/materials' || u.startsWith('/api/kb/turned'))).toEqual([]);
      cleanup();
    }
  });

  it('reaches the page with a non-canonical finding id and a non-hex material raw, with the page’s own text and no /api/kb request', async () => {
    const finding = await mount('/knowledge/findings/NOT-AN-ID', {});
    expect(await screen.findByText('This finding could not be found.')).toBeTruthy();
    expect(finding.urls.filter((u) => u.startsWith('/api/kb/'))).toEqual([]);
    cleanup();
    const book = await mount('/knowledge/book/ABC', {});
    expect(await screen.findByText('This book could not be found.')).toBeTruthy();
    expect(book.urls.filter((u) => u.startsWith('/api/kb/') || u === '/api/materials')).toEqual([]);
  });

  it('shows the not-found view for a learner on both book routes, with no request to /api/materials or /api/kb/turned', async () => {
    const book = await mount('/knowledge/book', {}, learner);
    await waitFor(() => expect(screen.getByText(/not found/i)).toBeTruthy());
    expect(book.urls.filter((u) => u === '/api/materials' || u.startsWith('/api/kb/turned'))).toEqual([]);
    cleanup();
    const page = await mount(`/knowledge/book/${MATERIAL}`, {}, learner);
    await waitFor(() => expect(screen.getByText(/not found/i)).toBeTruthy());
    expect(page.urls.filter((u) => u === '/api/materials' || u.startsWith('/api/kb/turned'))).toEqual([]);
  });

  it('passes a bad sector id to its page raw: the page’s own text, not the shell’s, and no /api/kb request', async () => {
    const page = await mount('/knowledge/sectors/A', {}, owner);
    expect(await screen.findByText('This sector could not be found.')).toBeTruthy();
    expect(screen.queryByText('Nothing lives at this address.')).toBeNull();
    expect(page.urls.filter((u) => u.startsWith('/api/kb/'))).toEqual([]);
  });

  it('reaches the page for the sector ids 2024, true and 1e5 as those strings', async () => {
    const f = await fixture();
    for (const id of ['2024', 'true', '1e5']) {
      const page = await mount(`/knowledge/sectors/${id}`, { [`/api/kb/sector?id=${id}`]: () => json(200, { ...f.sector_empty, id }) });
      await waitFor(() => expect(page.urls).toContain(`/api/kb/sector?id=${id}`));
      cleanup();
    }
  });

  it('renders /knowledge/sectors/my-notes/ as sector my-notes (the router strips the trailing slash; pinned at Green)', async () => {
    const f = await fixture();
    const page = await mount('/knowledge/sectors/my-notes/', { '/api/kb/sector?id=my-notes': () => json(200, f.sector_empty) });
    // The heading of the page is the sector's title; the not-found text is not shown.
    expect(await screen.findByRole('heading', { level: 1, name: 'My notes' })).toBeTruthy();
    expect(screen.queryByText('This sector could not be found.')).toBeNull();
    expect(page.urls.filter((u) => u.startsWith('/api/kb/sector'))).toEqual(['/api/kb/sector?id=my-notes']);
  });

  it('loads each route as a lazy chunk with the kb catalogues', () => {
    const routes = readFileSync(join(process.cwd(), 'src/app/routes.tsx'), 'utf8');
    for (const chunk of ['SectorsPage', 'SectorPage', 'FindingPage', 'ReviewPage', 'BookPages']) {
      expect(routes).toMatch(new RegExp(`withAreas\\(\\s*\\(\\) => import\\('\\.\\./kb/${chunk}'\\)[^)]*\\)[^\\]]*\\['kb'\\]`));
    }
    // The settings page's lazy declaration carries the catalogues, the settings route renders it.
    const settings = routes.match(/const SettingsPage = lazy\(withAreas\([\s\S]*?\)\);/);
    expect(settings?.[0]).toMatch(/'kb'/);
  });
});

describe('roles, the header and the first render (FR-UI-37)', () => {
  it('signs a signed-out visitor in through the shell’s redirect', async () => {
    const page = await mount('/knowledge', {}, 401);
    await waitFor(() => expect(page.navigateAway).toHaveBeenCalled());
  });

  it('shows the Knowledge header entry to a learner, linking to /knowledge', async () => {
    await mount('/', {}, learner);
    const link = await screen.findByRole('link', { name: 'Knowledge' });
    expect(link.getAttribute('href')).toBe('/knowledge');
  });

  it('sends no knowledge-base request on the first render of the lessons list', async () => {
    const page = await mount('/', { '/api/lessons': () => json(200, { lessons: [] }) });
    await screen.findByRole('link', { name: 'Knowledge' });
    expect(page.urls.filter((u) => u.startsWith('/api/kb/'))).toEqual([]);
  });
});

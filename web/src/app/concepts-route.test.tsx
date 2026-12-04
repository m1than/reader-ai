// @trace FR-UI-34
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { load } from './testing/load';

const owner = { id: '0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10', handle: 'ivan', role: 'owner', display_name: 'Ivan', consent: { evaluation: true, tuning: false } };
const learner = { ...owner, handle: 'lc-1a2b', role: 'learner', display_name: 'Анна' };

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

const mount = async (path: string, routes: Record<string, () => Response>) => {
  const { AppRoot } = await load(() => import('./AppRoot'));
  expect(AppRoot).toBeTypeOf('function');
  const urls: string[] = [];
  const fetchFn = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    urls.push(url);
    const handler = routes[url];
    return handler ? handler() : json(404, { error: 'not_found' });
  });
  await act(async () => {
    render(<AppRoot initialPath={path} fetch={fetchFn as unknown as typeof fetch} navigateAway={vi.fn()} />);
  });
  return { urls };
};

afterEach(cleanup);

describe('Concepts entry points (FR-UI-34)', () => {
  it('routes the owner to WEB-KB page inside the one main, with the header link', async () => {
    await mount('/concepts', {
      '/api/me': () => json(200, owner),
      '/api/kb/batches': () => json(200, { version: 0, batches: [] }),
    });
    await screen.findByRole('heading', { level: 1, name: 'Concepts to review' });
    expect(document.querySelectorAll('main#content')).toHaveLength(1);
    const link = screen.getByRole('link', { name: 'Concepts' });
    expect(link.getAttribute('href')).toBe('/concepts');
  });

  it('shows a learner not-found on /concepts and no link, without any /api/kb request', async () => {
    const { urls } = await mount('/concepts', { '/api/me': () => json(200, learner) });
    await waitFor(() => expect(screen.getByText(/not found/i)).toBeTruthy());
    expect(screen.queryByRole('link', { name: 'Concepts' })).toBeNull();
    expect(urls.filter((u) => u.startsWith('/api/kb/'))).toEqual([]);
  });

  it('loads the page as a lazy chunk with the kb catalogues', () => {
    const routes = readFileSync(join(process.cwd(), 'src/app/routes.tsx'), 'utf8');
    expect(routes).toMatch(/withAreas\(\s*\(\) => import\('\.\.\/kb\/ConceptsPage'\)[^)]*\)[^\]]*\['kb'\]/);
    const loaders = readFileSync(join(process.cwd(), 'src/ui/ru-loaders.ts'), 'utf8');
    expect(loaders).toContain("kb: () => import('../kb/messages.ru')");
  });
});

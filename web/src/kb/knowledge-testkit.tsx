// Test helper for WEB-KB's knowledge pages (FR-KBUI-5..14): a fake shell fetch over per-test routes, the app services,
// the query client and a memory router, as the pages run inside the shell. Used only by web/src/kb/*.test.tsx.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createMemoryHistory, createRootRoute, createRouter, RouterProvider } from '@tanstack/react-router';
import { act, render } from '@testing-library/react';
import { Fragment, useState, type ComponentType, type ReactNode } from 'react';
import { expect, vi } from 'vitest';
import { ServicesContext } from '../app/context';
import { readJson } from '../app/testing/fixtures';
import { load } from '../app/testing/load';

/** VEC-KBUI-2 (spec/fixtures/WEB-KB/knowledge.json): the synthetic route bodies, read as they are written. */
export const fx = (): Record<string, any> => readJson<Record<string, any>>('spec/fixtures/WEB-KB/knowledge.json');

export const OWNER = { id: '0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10', handle: 'ivan', role: 'owner', display_name: 'Ivan', consent: { evaluation: true, tuning: false } };
export const LEARNER = { ...OWNER, handle: 'lc-1a2b', role: 'learner', display_name: 'Анна' };

export const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

export type Reply = () => Response | Promise<Response>;
export type Call = { method: string; url: string; body: unknown };

/** A fetch over routes keyed "METHOD url" (the query string is part of the url); an unknown route answers 404. */
export const fakeFetch = (routes: Record<string, Reply>) => {
  const calls: Call[] = [];
  const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    calls.push({ method, url, body: init?.body === undefined ? undefined : JSON.parse(String(init.body)) });
    const reply = routes[`${method} ${url}`];
    return reply ? reply() : json(404, { error: 'not_found' });
  });
  return {
    fetch,
    calls,
    gets: () => calls.filter((c) => c.method === 'GET' && c.url !== '/api/me'),
    posts: () => calls.filter((c) => c.method !== 'GET'),
    /** Every call to the knowledge-base routes (the shell's /api/me is not one of them). */
    kb: () => calls.filter((c) => c.url.startsWith('/api/kb/')),
  };
};

/** The shell's own routes every page test needs: the role from /api/me (the page's local nav and its owner-only links). */
export const meRoute = (role: 'owner' | 'learner' = 'owner'): Record<string, Reply> => ({
  'GET /api/me': () => json(200, role === 'owner' ? OWNER : LEARNER),
});

/**
 * Mounts one page as the shell does: its services, a query client and a memory router whose root renders the page in
 * the one `main#content`. A page module that does not exist yet fails here, with the first assertion of the test.
 */
export const mount = async (
  Page: ComponentType<never> | undefined,
  props: Record<string, unknown>,
  routes: Record<string, Reply>,
  role: 'owner' | 'learner' = 'owner',
  opts: { ru?: boolean } = {},
) => {
  expect(Page, 'the page module exports its page component').toBeTypeOf('function');
  const i18n = await load(() => import('../ui/i18n'));
  if (opts.ru) {
    localStorage.setItem('reader-ai.locale', 'ru');
    await i18n.loadAreas(['app', 'kb']);
  }
  const Provider = (i18n.I18nProvider ?? Fragment) as ComponentType<{ children: ReactNode; languages?: readonly string[] }>;
  const f = fakeFetch({ ...meRoute(role), ...routes });
  const onUnauthorized = vi.fn();
  const navigateAway = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } } });
  const services = { api: {} as never, notify: vi.fn(), navigateAway, http: { fetch: f.fetch as unknown as typeof fetch, onUnauthorized } };
  const Component = Page as ComponentType<Record<string, unknown>>;
  // The page's props can change in place (a route param changes without a remount): `setProps` re-renders it so.
  const holder: { set?: (next: Record<string, unknown>) => void } = {};
  const Holder = () => {
    const [current, setCurrent] = useState(props);
    holder.set = setCurrent;
    return <Component {...current} />;
  };
  const router = createRouter({
    routeTree: createRootRoute({
      component: () => (
        <main id="content" tabIndex={-1}>
          <Holder />
        </main>
      ),
    }),
    history: createMemoryHistory({ initialEntries: ['/knowledge'] }),
  });
  await act(async () => {
    render(
      <Provider languages={['en-US']}>
        <ServicesContext.Provider value={services}>
          <QueryClientProvider client={client}>
            <RouterProvider router={router} />
          </QueryClientProvider>
        </ServicesContext.Provider>
      </Provider>,
    );
  });
  const setProps = (next: Record<string, unknown>) => act(() => holder.set?.(next));
  return { ...f, client, onUnauthorized, navigateAway, setProps };
};

/** A page module's export, loaded inside a test body (undefined while the module does not exist yet). */
export const pageOf = async (importer: () => Promise<Record<string, unknown>>, name: string) => {
  const mod = await load(importer);
  return mod[name] as ComponentType<never> | undefined;
};

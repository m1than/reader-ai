// @trace FR-KBUI-1 FR-KBUI-2 FR-KBUI-3 INV-KBUI-1 INV-KBUI-2 VEC-KBUI-1
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { findForbidden } from '../app/sourceScan';
import { readJson } from '../app/testing/fixtures';
import { load } from '../app/testing/load';

type Fx = Record<string, unknown> & { long: { id_chars: number; label_chars: number; source_chars: number } };
const fx = () => readJson<Fx>('spec/fixtures/WEB-KB/batches.json');
const B1 = '11111111-1111-4111-8111-111111111111';
const B2 = '22222222-2222-4222-8222-222222222222';
const T2 = 'Урок 2. Иерархические кошельки';

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

type Call = { method: string; url: string; body: unknown };
type Reply = () => Response | Promise<Response>;

const mount = async (routes: Record<string, Reply>) => {
  const page = await load(() => import('./ConceptsPage'));
  const ctx = await load(() => import('../app/context'));
  const rq = await import('@tanstack/react-query');
  expect(page.ConceptsPage).toBeTypeOf('function');
  const calls: Call[] = [];
  const fetchFn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    calls.push({ method, url, body: init?.body === undefined ? undefined : JSON.parse(String(init.body)) });
    const reply = routes[`${method} ${url}`];
    return reply ? reply() : json(404, { error: 'batch_not_found' });
  });
  const onUnauthorized = vi.fn();
  const client = new rq.QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } } });
  const services = { api: {} as never, notify: vi.fn(), navigateAway: vi.fn(), http: { fetch: fetchFn as unknown as typeof fetch, onUnauthorized } };
  await act(async () => {
    render(
      <ctx.ServicesContext.Provider value={services}>
        <rq.QueryClientProvider client={client}>
          <main id="content" tabIndex={-1}>
            <page.ConceptsPage />
          </main>
        </rq.QueryClientProvider>
      </ctx.ServicesContext.Provider>,
    );
  });
  return { calls, onUnauthorized };
};

const standard = (extra: Record<string, Reply> = {}): Record<string, Reply> => ({
  'GET /api/kb/batches': () => json(200, fx().two),
  [`GET /api/kb/batches/${B1}`]: () => json(200, fx().detail_own),
  [`GET /api/kb/batches/${B2}`]: () => json(200, fx().detail),
  ...extra,
});

const rowOf = (name: string) => screen.getByRole('button', { name: `Review ${name}` }).closest('li') as HTMLElement;
const expand = async (name: string) => {
  fireEvent.click(screen.getByRole('button', { name: `Review ${name}` }));
  await waitFor(() => expect(within(rowOf(name)).getByRole('button', { name: `Approve ${name}` })).toBeTruthy());
};
const posts = (calls: Call[]) => calls.filter((c) => c.method !== 'GET');

afterEach(cleanup);

describe('the list (FR-KBUI-1)', () => {
  it('shows the heading, lead, version and VEC-KBUI-1 batches in the order received', async () => {
    await mount(standard());
    await waitFor(() => expect(screen.getByRole('heading', { level: 1, name: 'Concepts to review' })).toBeTruthy());
    expect(
      screen.getByText('Each compiled lesson proposes its new concepts and the prerequisites between them. Approve a batch to add it to your concept registry.'),
    ).toBeTruthy();
    expect(screen.getByText('Registry version 3')).toBeTruthy();
    const list = screen.getByRole('list', { name: 'Concepts to review' });
    const items = within(list).getAllByRole('listitem');
    expect(items).toHaveLength(2);
    expect(within(items[0]!).getByText('Your own change')).toBeTruthy();
    expect(within(items[0]!).getByText('1 concept, 0 aliases, 0 prerequisites')).toBeTruthy();
    expect(within(items[1]!).getByText(T2).getAttribute('lang')).toBe('ru');
    expect(within(items[1]!).getByText('3 concepts, 1 alias, 2 prerequisites')).toBeTruthy();
    expect(items[1]!.querySelector('time')?.getAttribute('datetime')).toBe('2026-12-02T09:30:00+00:00');
    const review = within(items[1]!).getByRole('button', { name: `Review ${T2}` });
    expect(review.getAttribute('aria-expanded')).toBe('false');
    expect(within(items[0]!).getByRole('button', { name: 'Review Your own change' })).toBeTruthy();
  });

  it('shows the empty text', async () => {
    await mount({ 'GET /api/kb/batches': () => json(200, fx().empty) });
    await waitFor(() => expect(screen.getByText('No concepts are waiting for review.')).toBeTruthy());
    expect(screen.getByText('Registry version 0')).toBeTruthy();
  });

  it('shows a loading status with hidden text, then an error with Retry', async () => {
    let fail = true;
    let release: () => void = () => undefined;
    const held = new Promise<void>((r) => (release = r));
    await mount({
      'GET /api/kb/batches': async () => {
        await held;
        return fail ? json(503, { error: 'unavailable' }) : json(200, fx().empty);
      },
    });
    expect(screen.getByRole('status').textContent).toBe('Loading concepts');
    expect(screen.getByRole('status').getAttribute('aria-busy')).toBeNull();
    await act(async () => release());
    await waitFor(() => expect(screen.getByText('The concepts could not be loaded.')).toBeTruthy());
    fail = false;
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() => expect(screen.getByText('No concepts are waiting for review.')).toBeTruthy());
  });
});

describe('review (FR-KBUI-2)', () => {
  it('loads the details once per expansion and shows every section', async () => {
    const { calls } = await mount(standard());
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    expect(screen.queryByRole('button', { name: `Approve ${T2}` })).toBeNull();
    await expand(T2);
    const row = rowOf(T2);
    expect(screen.getByRole('button', { name: `Review ${T2}` }).getAttribute('aria-expanded')).toBe('true');
    for (const heading of ['New concepts', 'Aliases', 'Prerequisites', 'Not applied if you approve'])
      expect(within(row).getByRole('heading', { name: heading })).toBeTruthy();
    expect([...row.querySelectorAll('code')].map((c) => c.textContent)).toContain('con:hardened-derivation');
    // book and model strings inside a sentence are isolated (a bidi control cannot reorder the rest)
    expect([...row.querySelectorAll('bdi')].map((b) => b.textContent)).toEqual(
      expect.arrayContaining(['hd wallet', 'con:bip-32', 'con:seed', 'con:hardened-derivation']),
    );
    expect(within(row).getByText('Усиленная деривация')).toBeTruthy();
    expect(row.textContent).toContain('hd wallet → con:bip-32');
    expect(row.textContent).toContain('con:hardened-derivation requires con:bip-32');
    expect(within(row).getAllByText('Source (unverified, model-named):')).toHaveLength(1);
    expect(within(row).getByText('BIP-32, section Child key derivation')).toBeTruthy();
    expect(row.textContent).toContain('Prerequisite con:seed requires con:hardened-derivation: would close a cycle');
    expect(row.textContent).toContain('Alias hd wallet: conflicts with an existing alias');
    expect(within(row).getByRole('button', { name: `Reject ${T2}` })).toBeTruthy();
    for (const list of within(row).getAllByRole('list')) expect(list.getAttribute('role')).toBe('list');
    const gets = () => calls.filter((c) => c.url === `/api/kb/batches/${B2}`).length;
    expect(gets()).toBe(1);
    fireEvent.click(screen.getByRole('button', { name: `Review ${T2}` }));
    await waitFor(() => expect(screen.queryByRole('button', { name: `Approve ${T2}` })).toBeNull());
    expect(gets()).toBe(1);
    await expand(T2);
    expect(gets()).toBe(2);
  });

  it('never shows a drop kind or reason it does not know (no server text)', async () => {
    const detail = fx().detail as { dropped: Array<Record<string, unknown>> };
    const odd = { ...detail, dropped: [{ version: 4, kind: 'edge', item: ['con:a', 'con:b'], reason: 'g1_order' }] };
    await mount(standard({ [`GET /api/kb/batches/${B2}`]: () => json(200, odd) }));
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: `Review ${T2}` }));
    await waitFor(() => expect(within(rowOf(T2)).getByText('Something went wrong. Try again.')).toBeTruthy());
    expect(document.body.textContent).not.toContain('g1_order');
    expect(screen.queryByRole('button', { name: `Approve ${T2}` })).toBeNull();
  });

  it('omits empty sections', async () => {
    await mount(standard());
    await waitFor(() => expect(screen.getByRole('button', { name: 'Review Your own change' })).toBeTruthy());
    await expand('Your own change');
    const row = rowOf('Your own change');
    expect(within(row).getByRole('heading', { name: 'New concepts' })).toBeTruthy();
    for (const heading of ['Aliases', 'Prerequisites', 'Not applied if you approve'])
      expect(within(row).queryByRole('heading', { name: heading })).toBeNull();
  });

  it('renders markup and bidi characters as text, and long values wrap', async () => {
    const { long } = fx();
    const id = `con:${'a'.repeat(long.id_chars - 4)}`;
    const label = `L${'l'.repeat(long.label_chars - 1)}`;
    const source = `S${'s'.repeat(long.source_chars - 1)}`;
    await mount(
      standard({
        [`GET /api/kb/batches/${B1}`]: () =>
          json(200, { id: B1, concepts: [{ id, label }], aliases: [], edges: [{ concept_id: id, requires_id: 'con:seed', source }], dropped: [], restored: [] }),
      }),
    );
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    await expand(T2);
    expect(screen.getByText('BIP-32 <b>x</b> ‮derivation')).toBeTruthy();
    expect(document.querySelector('#content b')).toBeNull();
    await expand('Your own change');
    expect(screen.getByText(label)).toBeTruthy();
    expect(screen.getByText(source)).toBeTruthy();
    const css = readFileSync(join(process.cwd(), 'src/kb/kb.css'), 'utf8');
    expect(css).toMatch(/overflow-wrap:\s*anywhere/);
  });
});

describe('approve and reject (FR-KBUI-3)', () => {
  it('approves with the exact request, announces the version, closes open details and refetches', async () => {
    let listed = 0;
    const { calls } = await mount(
      standard({
        'GET /api/kb/batches': () => {
          listed += 1;
          const two = fx().two as { version: number; batches: unknown[] };
          return json(200, listed === 1 ? two : { version: 4, batches: [two.batches[0]] });
        },
        [`POST /api/kb/batches/${B2}/approve`]: () => json(200, fx().approved),
      }),
    );
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    await expand('Your own change');
    await expand(T2);
    fireEvent.click(screen.getByRole('button', { name: `Approve ${T2}` }));
    await waitFor(() => expect(screen.getByText('Approved. Registry version 4.')).toBeTruthy());
    expect(posts(calls)).toEqual([{ method: 'POST', url: `/api/kb/batches/${B2}/approve`, body: {} }]);
    await waitFor(() => expect(screen.queryByRole('button', { name: `Review ${T2}` })).toBeNull());
    // the other open row was closed: its review may have changed
    expect(screen.queryByRole('button', { name: 'Approve Your own change' })).toBeNull();
    const before = calls.filter((c) => c.url === `/api/kb/batches/${B1}`).length;
    await expand('Your own change');
    expect(calls.filter((c) => c.url === `/api/kb/batches/${B1}`).length).toBe(before + 1);
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Review Your own change' })));
  });

  it('shows the count of items an approval did not apply', async () => {
    await mount(standard({ [`POST /api/kb/batches/${B2}/approve`]: () => json(200, fx().approved_with_drops) }));
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    await expand(T2);
    fireEvent.click(screen.getByRole('button', { name: `Approve ${T2}` }));
    await waitFor(() => expect(screen.getByText('Approved. Registry version 4. 2 items were not applied.')).toBeTruthy());
  });

  it('rejects at once with the exact request and moves focus to the heading when the list empties', async () => {
    let listed = 0;
    const { calls } = await mount(
      standard({
        'GET /api/kb/batches': () => {
          listed += 1;
          const two = fx().two as { version: number; batches: unknown[] };
          return json(200, listed === 1 ? { version: 3, batches: [two.batches[1]] } : fx().empty);
        },
        [`POST /api/kb/batches/${B2}/reject`]: () => json(200, fx().rejected),
      }),
    );
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    await expand(T2);
    fireEvent.click(screen.getByRole('button', { name: `Reject ${T2}` }));
    await waitFor(() => expect(screen.getByText('Rejected.')).toBeTruthy());
    expect(posts(calls)).toEqual([{ method: 'POST', url: `/api/kb/batches/${B2}/reject`, body: {} }]);
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('heading', { level: 1, name: 'Concepts to review' })));
  });

  it('moves focus to the row that followed the decided one', async () => {
    const two = fx().two as { version: number; batches: Array<Record<string, unknown>> };
    const B3 = '44444444-4444-4444-8444-444444444444';
    const third = { ...two.batches[0], id: B3, lesson_title: 'Lesson three', lesson_id: '55555555-5555-4555-8555-555555555555' };
    let listed = 0;
    await mount(
      standard({
        'GET /api/kb/batches': () => {
          listed += 1;
          const rows = listed === 1 ? [two.batches[0], two.batches[1], third] : [two.batches[0], third];
          return json(200, { version: 3, batches: rows });
        },
        [`POST /api/kb/batches/${B2}/approve`]: () => json(200, fx().approved),
      }),
    );
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    await expand(T2);
    fireEvent.click(screen.getByRole('button', { name: `Approve ${T2}` }));
    // the middle of three rows was decided: focus goes to the row after it, not to the first
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Review Lesson three' })));
  });

  it.each([
    ['approve', 409, { error: 'batch_decided' }],
    ['reject', 409, { error: 'batch_decided' }],
    ['approve', 404, { error: 'batch_not_found' }],
    ['reject', 404, { error: 'batch_not_found' }],
  ])('%s answered %i says the batch is no longer waiting, closes open details, refetches and keeps focus', async (action, status, body) => {
    let listed = 0;
    await mount(
      standard({
        'GET /api/kb/batches': () => {
          listed += 1;
          const two = fx().two as { version: number; batches: unknown[] };
          return json(200, listed === 1 ? two : { version: 3, batches: [two.batches[0]] });
        },
        [`POST /api/kb/batches/${B2}/${action}`]: () => json(status, body),
      }),
    );
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    await expand('Your own change');
    await expand(T2);
    fireEvent.click(screen.getByRole('button', { name: `${action === 'approve' ? 'Approve' : 'Reject'} ${T2}` }));
    await waitFor(() => expect(screen.getByText('This batch is no longer waiting.')).toBeTruthy());
    expect(screen.queryByRole('button', { name: 'Approve Your own change' })).toBeNull();
    await waitFor(() => expect(listed).toBe(2));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Review Your own change' })));
  });

  it.each([
    ['approve', 403, { error: 'owner_only' }, 'Only the owner can review concepts.'],
    ['reject', 403, { error: 'owner_only' }, 'Only the owner can review concepts.'],
    ['approve', 503, { error: 'unavailable' }, 'Could not reach reader-ai. Try again.'],
    ['reject', 503, { error: 'unavailable' }, 'Could not reach reader-ai. Try again.'],
    ['approve', 400, { error: 'something_else' }, 'Something went wrong. Try again.'],
    ['reject', 400, { error: 'something_else' }, 'Something went wrong. Try again.'],
  ])('%s answered %i shows its message in the row with the buttons enabled', async (action, status, body, message) => {
    await mount(standard({ [`POST /api/kb/batches/${B2}/${action}`]: () => json(status, body) }));
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    await expand(T2);
    const name = `${action === 'approve' ? 'Approve' : 'Reject'} ${T2}`;
    fireEvent.click(screen.getByRole('button', { name }));
    await waitFor(() => expect(within(rowOf(T2)).getByText(message)).toBeTruthy());
    expect((screen.getByRole('button', { name }) as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByText('something_else')).toBeNull();
  });

  it.each(['approve', 'reject'])('%s: a network failure says it could not reach reader-ai', async (action) => {
    await mount(standard({ [`POST /api/kb/batches/${B2}/${action}`]: () => Promise.reject(new TypeError('offline')) }));
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    await expand(T2);
    fireEvent.click(screen.getByRole('button', { name: `${action === 'approve' ? 'Approve' : 'Reject'} ${T2}` }));
    await waitFor(() => expect(within(rowOf(T2)).getByText('Could not reach reader-ai. Try again.')).toBeTruthy());
  });

  it.each(['approve', 'reject'])('%s: a 401 goes to the shell sign-in redirect', async (action) => {
    const { onUnauthorized } = await mount(
      standard({ [`POST /api/kb/batches/${B2}/${action}`]: () => json(401, { error: 'unauthenticated' }) }),
    );
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    await expand(T2);
    fireEvent.click(screen.getByRole('button', { name: `${action === 'approve' ? 'Approve' : 'Reject'} ${T2}` }));
    await waitFor(() => expect(onUnauthorized).toHaveBeenCalledTimes(1));
  });

  it('disables the row buttons while a request runs', async () => {
    let release: () => void = () => undefined;
    const held = new Promise<void>((r) => (release = r));
    await mount(
      standard({
        [`POST /api/kb/batches/${B2}/approve`]: async () => {
          await held;
          return json(200, fx().approved);
        },
      }),
    );
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    await expand(T2);
    fireEvent.click(screen.getByRole('button', { name: `Approve ${T2}` }));
    await waitFor(() => expect((screen.getByRole('button', { name: `Approve ${T2}` }) as HTMLButtonElement).disabled).toBe(true));
    expect((screen.getByRole('button', { name: `Reject ${T2}` }) as HTMLButtonElement).disabled).toBe(true);
    await act(async () => release());
  });
});

describe('invariants', () => {
  it('INV-KBUI-1: load, expansion, collapse and refetch send only GETs', async () => {
    const { calls } = await mount(standard());
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    await expand(T2);
    fireEvent.click(screen.getByRole('button', { name: `Review ${T2}` }));
    await expand('Your own change');
    window.dispatchEvent(new Event('focus'));
    expect(calls.length).toBeGreaterThan(2);
    expect(posts(calls)).toEqual([]);
  });

  it('INV-KBUI-1: a refetch through Retry sends only GETs', async () => {
    let fail = true;
    const { calls } = await mount({ 'GET /api/kb/batches': () => (fail ? json(503, { error: 'unavailable' }) : json(200, fx().two)) });
    await waitFor(() => expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy());
    fail = false;
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() => expect(screen.getByRole('button', { name: `Review ${T2}` })).toBeTruthy());
    expect(calls.map((c) => c.method)).toEqual(['GET', 'GET']);
  });

  it('INV-KBUI-2: no HTML string sink in web/src/kb', () => {
    const dir = join(process.cwd(), 'src/kb');
    const files = readdirSync(dir).filter((f) => /\.tsx?$/.test(f) && !f.endsWith('.test.tsx'));
    expect(files.length).toBeGreaterThan(0);
    for (const f of files) {
      const text = readFileSync(join(dir, f), 'utf8');
      expect(text, f).not.toMatch(/dangerouslySetInnerHTML|innerHTML/);
      expect(findForbidden(text), f).toEqual([]);
    }
  });
});

// @trace FR-AUTHORING-5 FR-AUTHORING-4
// Propose sectors (WEB-AUTHORING FR-AUTHORING-5): one POST per confirmed click with an empty body; the confirm dialog
// before any request when a proposal exists; Cancel and Escape post nothing; 202 shows the drafting proposal.
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { createAuthoringPort } from '../api';
import { proposal } from '../testkit';
import { SectorsReview } from './SectorsReview';

afterEach(cleanup);

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
type Call = { method: string; url: string; body: unknown };

const server = (readProposals: unknown[], post: () => Response | Promise<Response>) => {
  const calls: Call[] = [];
  const fetchFn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost');
    calls.push({ method: init?.method ?? 'GET', url: url.pathname, body: init?.body });
    if (init?.method === 'POST') return post();
    return json(200, { approved: null, proposals: readProposals, lessons: [] });
  });
  return { fetch: fetchFn as unknown as typeof fetch, calls };
};
const mount = (s: { fetch: typeof fetch }) =>
  render(<SectorsReview courseId="c-fixture" port={createAuthoringPort({ fetch: s.fetch, onUnauthorized: vi.fn() })} />);
const posts = (s: { calls: Call[] }) => s.calls.filter((c) => c.method === 'POST');

describe('Propose sectors (FR-AUTHORING-5)', () => {
  it('with no proposal, a click posts directly to the proposals route with no body and shows the drafting proposal', async () => {
    const s = server([], () => json(202, proposal({ state: 'drafting', sectors: [] })));
    mount(s);
    fireEvent.click(await screen.findByRole('button', { name: 'Propose sectors' }));
    await waitFor(() => expect(posts(s)).toHaveLength(1));
    expect(posts(s)[0]!.url).toBe('/api/courses/c-fixture/sectors/proposals');
    expect(posts(s)[0]!.body).toBeUndefined();
    expect(await screen.findByText('Drafting')).toBeTruthy();
  });

  it('with a proposal in place, the confirm dialog comes first and names its cost; the confirm posts once', async () => {
    const s = server([proposal({ cost_usd: '0.21' })], () => json(202, proposal({ id: 'p-2', state: 'drafting', sectors: [] })));
    mount(s);
    fireEvent.click(await screen.findByRole('button', { name: 'Propose sectors' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Propose sectors again? The current proposal is replaced; its model call cost $0.21.')).toBeTruthy();
    expect(posts(s)).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Propose sectors' }));
    await waitFor(() => expect(posts(s)).toHaveLength(1));
  });

  it('Cancel and Escape close the dialog and post nothing; focus returns to the control', async () => {
    const s = server([proposal()], () => json(202, proposal({ state: 'drafting', sectors: [] })));
    mount(s);
    const control = await screen.findByRole('button', { name: 'Propose sectors' });
    fireEvent.click(control);
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(document.activeElement).toBe(control);
    fireEvent.click(control);
    fireEvent.keyDown(await screen.findByRole('dialog'), { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(posts(s)).toHaveLength(0);
  });

  it('the control is disabled while the request is in flight', async () => {
    const s = server([], () => new Promise<Response>(() => undefined));
    mount(s);
    fireEvent.click(await screen.findByRole('button', { name: 'Propose sectors' }));
    await waitFor(() => expect((screen.getByRole('button', { name: 'Propose sectors' }) as HTMLButtonElement).disabled).toBe(true));
  });

  it('409 no_plan says the course has no plan yet', async () => {
    const s = server([], () => json(409, { error: 'no_plan' }));
    mount(s);
    fireEvent.click(await screen.findByRole('button', { name: 'Propose sectors' }));
    expect(await screen.findByText('This course has no plan yet.')).toBeTruthy();
  });
});

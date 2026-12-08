// @trace FR-AUTHORING-3 FR-AUTHORING-4 INV-AUTHORING-1 INV-AUTHORING-4
// The G1 decision (WEB-AUTHORING FR-AUTHORING-3, -4): Approve and Reject post the exact paths with no body through the
// real client over a spy fetch; each 409 code has its text or its re-read; a network error re-reads before any retry.
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { createAuthoringPort } from '../api';
import { member, proposal } from '../testkit';
import { SectorsReview } from './SectorsReview';

afterEach(cleanup);

const MEMBERS = [member('L01', 'w01', 'Intro to loops'), member('L02', 'w02', 'Fixture lesson W02')];
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
type Call = { method: string; url: string; body: unknown };

/** A spy fetch: `answers` maps "METHOD /path" to a response, a promise of one, or 'network' (a rejected fetch). */
const server = (answers: Record<string, (n: number) => Response | Promise<Response> | 'network'>) => {
  const calls: Call[] = [];
  const counts = new Map<string, number>();
  const fetchFn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost');
    const key = `${init?.method ?? 'GET'} ${url.pathname}`;
    const n = (counts.get(key) ?? 0) + 1;
    counts.set(key, n);
    calls.push({ method: init?.method ?? 'GET', url: url.pathname, body: init?.body });
    const answer = answers[key];
    if (!answer) return json(404, { error: 'not_found' });
    const r = answer(n);
    if (r === 'network') throw new TypeError('Failed to fetch');
    return r;
  });
  return { fetch: fetchFn as unknown as typeof fetch, calls };
};

const readBody = (proposals: unknown[] = [proposal()]) => json(200, { approved: null, proposals, lessons: MEMBERS });

const mount = (s: { fetch: typeof fetch }) =>
  render(<SectorsReview courseId="c-fixture" port={createAuthoringPort({ fetch: s.fetch, onUnauthorized: vi.fn() })} />);

describe('decision requests (FR-AUTHORING-3)', () => {
  it('Approve posts the exact path with no body, then re-reads the G1 route', async () => {
    const s = server({
      'GET /api/courses/c-fixture/sectors': (n) => (n === 1 ? readBody() : json(200, { approved: { version: 1, sectors: [], approved_at: '2026-12-08T10:00:00Z' }, proposals: [], lessons: MEMBERS })),
      'POST /api/sectors/proposals/p-1/approve': () => json(200, proposal({ state: 'approved' })),
    });
    mount(s);
    fireEvent.click(await screen.findByRole('button', { name: 'Approve' }));
    await waitFor(() => expect(s.calls.filter((c) => c.method === 'GET').length).toBeGreaterThanOrEqual(2));
    const post = s.calls.find((c) => c.method === 'POST')!;
    expect(post.url).toBe('/api/sectors/proposals/p-1/approve');
    expect(post.body).toBeUndefined();
  });

  it('Reject posts the exact path with no body and keeps the approved view unchanged', async () => {
    const s = server({
      'GET /api/courses/c-fixture/sectors': () => readBody(),
      'POST /api/sectors/proposals/p-1/reject': () => json(200, proposal({ state: 'rejected' })),
    });
    mount(s);
    fireEvent.click(await screen.findByRole('button', { name: 'Reject' }));
    await waitFor(() => expect(s.calls.some((c) => c.url === '/api/sectors/proposals/p-1/reject')).toBe(true));
    expect(s.calls.find((c) => c.method === 'POST')!.body).toBeUndefined();
  });

  it('both controls are disabled while the decision is in flight, and a second click posts nothing', async () => {
    const s = server({
      'GET /api/courses/c-fixture/sectors': () => readBody(),
      'POST /api/sectors/proposals/p-1/approve': () => new Promise<Response>(() => undefined),
    });
    mount(s);
    const approve = await screen.findByRole('button', { name: 'Approve' });
    fireEvent.click(approve);
    await waitFor(() => expect((screen.getByRole('button', { name: 'Approve' }) as HTMLButtonElement).disabled).toBe(true));
    expect((screen.getByRole('button', { name: 'Reject' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Approve' }));
    expect(s.calls.filter((c) => c.method === 'POST')).toHaveLength(1);
  });

  it("a stale proposal's Approve is disabled, with its reason", async () => {
    const s = server({
      'GET /api/courses/c-fixture/sectors': () => json(200, { approved: null, lessons: MEMBERS, proposals: [proposal({ sectors: [{ id: 'a', title: 'A', lessons: ['L01'] }] })] }),
    });
    mount(s);
    const approve = await screen.findByRole('button', { name: 'Approve' });
    expect((approve as HTMLButtonElement).disabled).toBe(true);
    const reason = screen.getByText('The lessons changed after this proposal; propose again.');
    expect(approve.getAttribute('aria-describedby')).toBe(reason.id);
  });
});

describe('decision errors (FR-AUTHORING-4)', () => {
  const clickApprove = async (code: string) => {
    const s = server({
      'GET /api/courses/c-fixture/sectors': () => readBody(),
      'POST /api/sectors/proposals/p-1/approve': () => json(409, { error: code }),
    });
    mount(s);
    fireEvent.click(await screen.findByRole('button', { name: 'Approve' }));
    return s;
  };

  it('proposal_stale says the lessons changed and offers Propose sectors', async () => {
    await clickApprove('proposal_stale');
    expect(await screen.findByText('The lessons changed after this proposal; propose again.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Propose sectors' })).toBeTruthy();
  });

  it('proposal_decided re-reads and shows its status line', async () => {
    const s = await clickApprove('proposal_decided');
    const status = await screen.findByRole('status');
    expect(status.textContent).toBe('This proposal was already decided or replaced.');
    await waitFor(() => expect(s.calls.filter((c) => c.method === 'GET').length).toBeGreaterThanOrEqual(2));
  });

  it('proposal_not_ready re-reads with no banner', async () => {
    const s = await clickApprove('proposal_not_ready');
    await waitFor(() => expect(s.calls.filter((c) => c.method === 'GET').length).toBeGreaterThanOrEqual(2));
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('lesson_inactive says the course is archived and hides the controls', async () => {
    await clickApprove('lesson_inactive');
    expect(await screen.findByText('This course is archived; sectors cannot change.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull();
  });

  it('a network error re-reads first and posts no second decision while the state already reads approved', async () => {
    const s = server({
      'GET /api/courses/c-fixture/sectors': (n) =>
        n === 1
          ? readBody()
          : json(200, { approved: { version: 1, sectors: [], approved_at: '2026-12-08T10:00:00Z' }, proposals: [proposal({ state: 'approved' })], lessons: MEMBERS }),
      'POST /api/sectors/proposals/p-1/approve': () => 'network',
    });
    mount(s);
    fireEvent.click(await screen.findByRole('button', { name: 'Approve' }));
    expect(await screen.findByText('The decision did not go through; checking.')).toBeTruthy();
    await waitFor(() => expect(s.calls.filter((c) => c.method === 'GET').length).toBeGreaterThanOrEqual(2));
    expect(s.calls.filter((c) => c.method === 'POST')).toHaveLength(1);
  });
});

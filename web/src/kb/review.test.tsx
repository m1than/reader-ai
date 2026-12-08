// @trace FR-KBUI-8 INV-KBUI-3 INV-KBUI-5
// WEB-KB's review queue (FR-KBUI-8): the waiting and orphaned sections, one POST per click with {} (INV-KBUI-3), the
// status line, the focus after a decision, the refetch and cache invalidation, and the 409 and 404 paths.
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { fx, json, mount, pageOf, type Reply } from './knowledge-testkit';

afterEach(cleanup);

const CONCLUSION = '8293a4b5-c6d7-4b4c-9d5e-6f708192a3b4';
const QUESTION = '93a4b5c6-d7e8-4c5d-8e6f-708192a3b4c5';
const pageFor = () => pageOf(() => import('./ReviewPage'), 'ReviewPage');
const deferred = () => {
  let resolve: (r: Response) => void = () => undefined;
  const promise = new Promise<Response>((r) => {
    resolve = r;
  });
  return { promise, resolve };
};
const withoutFirst = () => {
  const r = structuredClone(fx().review);
  r.proposed = r.proposed.slice(1);
  r.proposed_total = 1;
  return r;
};
const reviewRoute = (decision: Reply, after: unknown = withoutFirst()): Record<string, Reply> => {
  let reads = 0;
  return {
    'GET /api/kb/review': () => json(200, reads++ === 0 ? fx().review : after),
    [`POST /api/kb/findings/${CONCLUSION}/accept`]: decision,
    [`POST /api/kb/findings/${CONCLUSION}/reject`]: decision,
    [`POST /api/kb/findings/${QUESTION}/accept`]: decision,
    [`POST /api/kb/findings/${QUESTION}/reject`]: decision,
  };
};

describe('the queue (FR-KBUI-8)', () => {
  it('shows the heading, the lead, the waiting rows in order with their buttons, and the orphaned rows without buttons', async () => {
    const page = await mount(await pageFor(), {}, { 'GET /api/kb/review': () => json(200, fx().review) });
    expect(await screen.findByRole('heading', { level: 1, name: 'Findings to review' })).toBeTruthy();
    expect(screen.getByText('Accept a finding to add it to your knowledge map. Reject one to keep it out of it.')).toBeTruthy();
    const waiting = within(screen.getByRole('list', { name: 'Waiting for review' })).getAllByRole('listitem');
    expect(waiting).toHaveLength(2);
    expect(within(waiting[0]!).getByRole('button', { name: 'Accept conclusion 1' })).toBeTruthy();
    expect(within(waiting[0]!).getByRole('button', { name: 'Reject conclusion 1' })).toBeTruthy();
    expect(within(waiting[1]!).getByRole('button', { name: 'Accept open question 2' })).toBeTruthy();
    expect(within(waiting[0]!).getByText('Written by an agent')).toBeTruthy();
    expect(within(waiting[1]!).getByText('bitcoin/wallets')).toBeTruthy();
    const orphaned = within(screen.getByRole('list', { name: 'Orphaned' })).getAllByRole('listitem');
    expect(orphaned).toHaveLength(1);
    expect(orphaned[0]!.querySelector('button')).toBeNull();
    expect(screen.getByText('These findings cite passages that are no longer in an active pack. They return to the queue when the passage is found again.')).toBeTruthy();
    expect(screen.queryByText(/^Showing /)).toBeNull();
    expect(page.gets().map((c) => c.url)).toEqual(['/api/kb/review']);
    expect(page.posts()).toEqual([]);
  });

  it('shows the totals when a total is above the rows shown', async () => {
    const body = { ...fx().review, proposed_total: 3, orphaned_total: 5 };
    await mount(await pageFor(), {}, { 'GET /api/kb/review': () => json(200, body) });
    expect(await screen.findByText('Showing 2 of 3')).toBeTruthy();
    expect(screen.getByText('Showing 1 of 5')).toBeTruthy();
  });

  it('omits the orphaned section when orphaned_total is 0, and says nothing is waiting on an empty queue', async () => {
    await mount(await pageFor(), {}, { 'GET /api/kb/review': () => json(200, fx().review_empty) });
    expect(await screen.findByText('Nothing is waiting for review.')).toBeTruthy();
    expect(screen.queryByRole('list', { name: 'Orphaned' })).toBeNull();
  });

  it('gives a learner the same queue with GET requests only', async () => {
    const page = await mount(await pageFor(), {}, { 'GET /api/kb/review': () => json(200, fx().review) }, 'learner');
    expect(await screen.findByRole('button', { name: 'Accept conclusion 1' })).toBeTruthy();
    expect(page.posts()).toEqual([]);
  });

  it('shows the Loading status and the error with Retry', async () => {
    await mount(await pageFor(), {}, { 'GET /api/kb/review': () => new Promise<Response>(() => undefined) });
    expect(screen.getByRole('status').textContent).toContain('Loading the review queue');
    cleanup();
    let attempt = 0;
    const page = await mount(await pageFor(), {}, { 'GET /api/kb/review': () => (attempt++ === 0 ? json(500, { error: 'x' }) : json(200, fx().review)) });
    fireEvent.click(await screen.findByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('button', { name: 'Accept conclusion 1' })).toBeTruthy();
    expect(page.gets()).toHaveLength(2);
  });
});

describe('a decision (FR-KBUI-8, INV-KBUI-3)', () => {
  it('sends one POST with {} on the click, shows Accepted., removes the row and focuses the next Accept', async () => {
    const page = await mount(await pageFor(), {}, reviewRoute(() => json(200, fx().accept)));
    fireEvent.click(await screen.findByRole('button', { name: 'Accept conclusion 1' }));
    expect(await screen.findByText('Accepted.')).toBeTruthy();
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Accept conclusion 1' })).toBeNull());
    expect(page.posts()).toEqual([{ method: 'POST', url: `/api/kb/findings/${CONCLUSION}/accept`, body: {} }]);
    expect(document.activeElement?.textContent).toBe('Accept open question 1');
    expect(page.gets().map((c) => c.url)).toEqual(['/api/kb/review', '/api/kb/review']);
  });

  it('sends the reject POST, shows Rejected. and moves focus to the heading when the queue is empty', async () => {
    let reads = 0;
    const one = { ...fx().review, proposed: [fx().review.proposed[1]], proposed_total: 1 };
    const page = await mount(
      await pageFor(),
      {},
      {
        'GET /api/kb/review': () => json(200, reads++ === 0 ? one : fx().review_empty),
        [`POST /api/kb/findings/${QUESTION}/reject`]: () => json(200, fx().reject),
      },
    );
    fireEvent.click(await screen.findByRole('button', { name: 'Reject open question 1' }));
    expect(await screen.findByText('Rejected.')).toBeTruthy();
    expect(page.posts()).toEqual([{ method: 'POST', url: `/api/kb/findings/${QUESTION}/reject`, body: {} }]);
    await waitFor(() => expect(document.activeElement?.textContent).toBe('Waiting for review'));
  });

  it('disables both buttons of the busy row while its POST runs', async () => {
    const gate = deferred();
    await mount(await pageFor(), {}, reviewRoute(() => gate.promise));
    fireEvent.click(await screen.findByRole('button', { name: 'Accept conclusion 1' }));
    const row = screen.getByRole('button', { name: 'Accept conclusion 1' }).closest('li') as HTMLElement;
    await waitFor(() => expect((within(row).getByRole('button', { name: 'Reject conclusion 1' }) as HTMLButtonElement).disabled).toBe(true));
    expect((within(row).queryByRole('button', { name: 'Accept conclusion 1' }) as HTMLButtonElement | null)?.disabled).toBe(true);
    gate.resolve(json(200, fx().accept));
  });

  it('holds row 1’s POST: row 2’s buttons are disabled too (no second POST), and the status line exists, empty, after load', async () => {
    const gate = deferred();
    await mount(await pageFor(), {}, reviewRoute(() => gate.promise));
    await screen.findByRole('button', { name: 'Accept conclusion 1' });
    // Once loaded, the loading status is gone and the queue's own live region is the only status: present and empty.
    const live = screen.getAllByRole('status', { hidden: true });
    expect(live).toHaveLength(1);
    expect(live[0]!.textContent).toBe('');
    fireEvent.click(await screen.findByRole('button', { name: 'Accept conclusion 1' }));
    await waitFor(() => expect((screen.getByRole('button', { name: 'Accept open question 2' }) as HTMLButtonElement).disabled).toBe(true));
    expect((screen.getByRole('button', { name: 'Reject open question 2' }) as HTMLButtonElement).disabled).toBe(true);
    gate.resolve(json(200, fx().accept));
  });

  it('invalidates the knowledge-base queries, so a sector, a finding and a book view are refetched on their next view', async () => {
    const page = await mount(await pageFor(), {}, reviewRoute(() => json(200, fx().accept)));
    page.client.setQueryData(['kb', 'knowledge', 'sector', 'bitcoin'], { id: 'bitcoin' });
    page.client.setQueryData(['kb', 'knowledge', 'finding', QUESTION], { id: QUESTION });
    page.client.setQueryData(['kb', 'knowledge', 'turned', 'm'], { sections: [] });
    page.client.setQueryData(['kb', 'knowledge', 'sectors', null], { sectors: [] });
    page.client.setQueryData(['kb', 'knowledge', 'sectors', 'bitcoin'], { sectors: [] });
    fireEvent.click(await screen.findByRole('button', { name: 'Accept conclusion 1' }));
    await screen.findByText('Accepted.');
    for (const key of [
      ['kb', 'knowledge', 'sector', 'bitcoin'],
      ['kb', 'knowledge', 'finding', QUESTION],
      ['kb', 'knowledge', 'turned', 'm'],
      ['kb', 'knowledge', 'sectors', null],
      ['kb', 'knowledge', 'sectors', 'bitcoin'],
    ]) {
      expect(page.client.getQueryState(key)?.isInvalidated).toBe(true);
    }
  });

  it('says "This finding is no longer waiting." on a 409 and refetches the queue', async () => {
    const page = await mount(await pageFor(), {}, reviewRoute(() => json(409, { error: 'finding_decided' })));
    fireEvent.click(await screen.findByRole('button', { name: 'Accept conclusion 1' }));
    expect(await screen.findByText('This finding is no longer waiting.')).toBeTruthy();
    await waitFor(() => expect(page.gets()).toHaveLength(2));
  });

  it('says the same on a 404 from a reject, and does not show the not-found text in the row', async () => {
    const page = await mount(await pageFor(), {}, reviewRoute(() => json(404, { error: 'finding_not_found' })));
    fireEvent.click(await screen.findByRole('button', { name: 'Reject conclusion 1' }));
    expect(await screen.findByText('This finding is no longer waiting.')).toBeTruthy();
    expect(screen.queryByText('This finding could not be found.')).toBeNull();
    await waitFor(() => expect(page.gets()).toHaveLength(2));
  });

  it('says the same for a 404 on an accept and a 409 on a reject (both POSTs of FR-KBUI-8)', async () => {
    const page = await mount(await pageFor(), {}, reviewRoute(() => json(404, { error: 'finding_not_found' })));
    fireEvent.click(await screen.findByRole('button', { name: 'Accept conclusion 1' }));
    expect(await screen.findByText('This finding is no longer waiting.')).toBeTruthy();
    await waitFor(() => expect(page.gets()).toHaveLength(2));
    cleanup();
    const second = await mount(await pageFor(), {}, reviewRoute(() => json(409, { error: 'finding_decided' })));
    fireEvent.click(await screen.findByRole('button', { name: 'Reject conclusion 1' }));
    expect(await screen.findByText('This finding is no longer waiting.')).toBeTruthy();
    await waitFor(() => expect(second.gets()).toHaveLength(2));
  });

  it('shows "Could not reach reader-ai. Try again." in the row on a 503, with the buttons enabled', async () => {
    await mount(await pageFor(), {}, reviewRoute(() => json(503, { error: 'unavailable' })));
    fireEvent.click(await screen.findByRole('button', { name: 'Accept conclusion 1' }));
    const row = (await screen.findByText('Could not reach reader-ai. Try again.')).closest('li') as HTMLElement;
    expect((within(row).getByRole('button', { name: 'Accept conclusion 1' }) as HTMLButtonElement).disabled).toBe(false);
  });
});

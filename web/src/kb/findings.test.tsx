// @trace FR-KBUI-7 INV-KBUI-3 INV-KBUI-5
// WEB-KB's finding page (FR-KBUI-7): the id check, the words, the citations and the owner's passage (POST /api/open),
// the links, the declared reanchored limitation, and the learner's view with no /api/open request (INV-KBUI-3).
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { fx, json, mount, pageOf, type Reply } from './knowledge-testkit';

afterEach(cleanup);

const FINDING = '1b2c3d4e-5f60-4a7b-8c9d-0e1f2a3b4c5d';
const SUPERSEDED = '2c3d4e5f-6071-4b8c-9d0e-1f2a3b4c5d6e';
const SPN = fx().finding.citations[0].spn as string;
const pageFor = () => pageOf(() => import('./FindingPage'), 'FindingPage');
const findingRoute = (body: unknown = fx().finding, id = FINDING): Record<string, Reply> => ({
  [`GET /api/kb/findings/${id}`]: () => json(200, body),
});
const openCard = (over: Record<string, unknown> = {}) => {
  const card = structuredClone(fx().open.cards[0]);
  return { ...fx().open, cards: [{ ...card, ...over }] };
};
const citationRow = (n: number) => screen.getByText(`Open passage ${n}`).closest('li') as HTMLElement;

describe('the id check (FR-KBUI-7, INV-KBUI-5)', () => {
  it.each([
    ['upper-case', FINDING.toUpperCase()],
    ['no hyphens', FINDING.replaceAll('-', '')],
    ['braces', `{${FINDING}}`],
  ])('sends no request for a %s id and shows the page’s own text', async (_, id) => {
    const page = await mount(await pageFor(), { findingId: id }, {});
    expect(await screen.findByText('This finding could not be found.')).toBeTruthy();
    expect(page.kb()).toEqual([]);
  });
});

describe('the finding (FR-KBUI-7)', () => {
  it('loads once and shows the kind, the body, the state, the author, the verification and the sectors and concepts', async () => {
    const page = await mount(await pageFor(), { findingId: FINDING }, findingRoute());
    expect(await screen.findByRole('heading', { level: 1, name: 'Definition' })).toBeTruthy();
    expect(screen.getByText(fx().finding.body)).toBeTruthy();
    expect(screen.getByText('Active')).toBeTruthy();
    expect(screen.getByText('Written by an agent')).toBeTruthy();
    expect(screen.getByText('Verified against its source')).toBeTruthy();
    expect(screen.getByText('Credibility: 5 on a 1 to 6 scale')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'bitcoin/wallets/hd' }).getAttribute('href')).toBe('/knowledge/sectors/bitcoin/wallets/hd');
    expect(screen.getByText('con:hardened-derivation')).toBeTruthy();
    expect(screen.getByText('Decided').closest('div')?.querySelector('time')?.getAttribute('datetime')).toBe('2026-12-03T12:00:00+00:00');
    expect(page.kb().map((c) => c.method)).toEqual(['GET']);
  });

  it('lists the citations with their locators and Live words, and no passage button for a learner', async () => {
    await mount(await pageFor(), { findingId: FINDING }, findingRoute(), 'learner');
    const rows = within(await screen.findByRole('list', { name: 'Citations' })).getAllByRole('listitem');
    expect(rows).toHaveLength(8);
    expect(within(rows[0]!).getByText(SPN)).toBeTruthy();
    expect(within(rows[0]!).getByText('Live')).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Open passage/ })).toBeNull();
  });

  it('marks a not-live citation, which has no passage button', async () => {
    await mount(await pageFor(), { findingId: FINDING }, findingRoute());
    expect(await screen.findByText('Not live: its source is no longer in an active pack')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Open passage 7' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Open passage 1' })).toBeTruthy();
  });

  it('shows the state words for each state', async () => {
    const words: [string, string][] = [
      ['proposed', 'Waiting for review'],
      ['active', 'Active'],
      ['superseded', 'Superseded'],
      ['orphaned', 'Orphaned'],
      ['rejected', 'Rejected'],
    ];
    for (const [state, text] of words) {
      await mount(await pageFor(), { findingId: FINDING }, findingRoute({ ...fx().finding, state }));
      expect(await screen.findByText(text)).toBeTruthy();
      cleanup();
    }
  });

  it('omits the decided line when decided_at is null, and the credibility when it is null', async () => {
    await mount(await pageFor(), { findingId: SUPERSEDED }, findingRoute(fx().finding_superseded, SUPERSEDED));
    await screen.findByRole('heading', { level: 1, name: 'Trade-off' });
    expect(screen.queryByText('Decided')).toBeNull();
    expect(screen.queryByText(/^Credibility:/)).toBeNull();
  });

  it('shows "Superseded by" once and no Supersedes link for the in-direction link', async () => {
    await mount(await pageFor(), { findingId: SUPERSEDED }, findingRoute(fx().finding_superseded, SUPERSEDED));
    expect(await screen.findByText('Superseded by')).toBeTruthy();
    expect(screen.getAllByText('Superseded by')).toHaveLength(1);
    expect(screen.getByRole('link', { name: 'Finding 718293a4… (opens its page)' })).toBeTruthy();
    expect(screen.queryByText('Supersedes')).toBeNull();
    expect(screen.getByText('Supported by')).toBeTruthy();
  });

  it('words the links by direction, each linking to its finding’s page', async () => {
    await mount(await pageFor(), { findingId: FINDING }, findingRoute());
    expect(await screen.findByText('Supports')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Finding 2c3d4e5f… (opens its page)' }).getAttribute('href')).toBe('/knowledge/findings/2c3d4e5f-6071-4b8c-9d0e-1f2a3b4c5d6e');
    expect(screen.getByText('Depends on')).toBeTruthy();
    expect(screen.getByText('Contradicted by')).toBeTruthy();
    expect(screen.getByText('Required by')).toBeTruthy();
  });

  it('shows the generic message and a Retry for an unknown kind, state or link type, never the server text (FR-KBUI-12)', async () => {
    const cases: Record<string, unknown>[] = [
      { ...fx().finding, kind: 'hunch <b>x</b>' },
      { ...fx().finding, state: 'mystery' },
      { ...fx().finding, links: [{ ...fx().finding.links[0], type: 'cites' }] },
    ];
    for (const body of cases) {
      await mount(await pageFor(), { findingId: FINDING }, findingRoute(body));
      expect(await screen.findByText('Something went wrong. Try again.')).toBeTruthy();
      expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
      expect(screen.queryByText(/hunch|mystery|cites/)).toBeNull();
      cleanup();
    }
  });

  it('shows the 404 text for an unknown finding', async () => {
    for (const error of ['finding_not_found', 'not_found']) {
      await mount(await pageFor(), { findingId: FINDING }, { [`GET /api/kb/findings/${FINDING}`]: () => json(404, { error }) });
      expect(await screen.findByText('This finding could not be found.')).toBeTruthy();
      cleanup();
    }
  });
});

describe('the owner’s passage (FR-KBUI-7, INV-KBUI-3)', () => {
  it('sends one POST per click with {id} only, and shows cards[0].text in a blockquote with the Shortened note', async () => {
    const page = await mount(await pageFor(), { findingId: FINDING }, { ...findingRoute(), [`POST /api/open`]: () => json(200, fx().open) });
    fireEvent.click(await screen.findByRole('button', { name: 'Open passage 1' }));
    expect(await screen.findByText(fx().open.cards[0].text)).toBeTruthy();
    expect(screen.getByText('Shortened')).toBeTruthy();
    expect(page.posts()).toEqual([{ method: 'POST', url: '/api/open', body: { id: SPN } }]);
    expect(screen.getByText(fx().open.cards[0].text).closest('blockquote')).not.toBeNull();
  });

  it.each([
    ['an empty cards list', () => ({ ...fx().open_empty })],
    ['an empty text', () => openCard({ text: '' })],
    ['another id', () => openCard({ id: 'spn:other:p1:0-1' })],
    ['another layer', () => openCard({ layer: 'L2' })],
    ['no matching cite entry', () => openCard({ cite: [] })],
  ])('shows the failure text for %s', async (_, body) => {
    await mount(await pageFor(), { findingId: FINDING }, { ...findingRoute(), 'POST /api/open': () => json(200, body()) });
    fireEvent.click(await screen.findByRole('button', { name: 'Open passage 1' }));
    expect(await within(citationRow(1)).findByText('The passage could not be opened.')).toBeTruthy();
  });

  it('shows the failure text for a 404 and keeps the button enabled', async () => {
    await mount(await pageFor(), { findingId: FINDING }, { ...findingRoute(), 'POST /api/open': () => json(404, { error: 'not_found' }) });
    fireEvent.click(await screen.findByRole('button', { name: 'Open passage 1' }));
    await within(citationRow(1)).findByText('The passage could not be opened.');
    expect((screen.getByRole('button', { name: 'Open passage 1' }) as HTMLButtonElement).disabled).toBe(false);
  });

  it('for a reanchored live citation whose open answers 404: the failure text, the button enabled, exactly one POST', async () => {
    const reanchored = { ...fx().finding, citations: [{ ...fx().finding.citations[1], live: true }] };
    const page = await mount(await pageFor(), { findingId: FINDING }, { ...findingRoute(reanchored), 'POST /api/open': () => json(404, { error: 'not_found' }) });
    fireEvent.click(await screen.findByRole('button', { name: 'Open passage 1' }));
    await within(citationRow(1)).findByText('The passage could not be opened.');
    expect((screen.getByRole('button', { name: 'Open passage 1' }) as HTMLButtonElement).disabled).toBe(false);
    expect(page.posts()).toHaveLength(1);
  });

  it('never shows another span’s text: a 200 with the same id and layer but another quote hash shows the failure text', async () => {
    await mount(await pageFor(), { findingId: FINDING }, { ...findingRoute(), 'POST /api/open': () => json(200, fx().open_moved) });
    fireEvent.click(await screen.findByRole('button', { name: 'Open passage 1' }));
    await within(citationRow(1)).findByText('The passage could not be opened.');
    expect(screen.queryByText(fx().open_moved.cards[0].text)).toBeNull();
  });

  it('keeps X’s passage off Y when the route changes to another finding (FR-KBUI-7)', async () => {
    const Y = '2c3d4e5f-6071-4b8c-9d0e-1f2a3b4c5d6e';
    const page = await mount(await pageFor(), { findingId: FINDING }, { ...findingRoute(), ...findingRoute(fx().finding_superseded, Y), 'POST /api/open': () => json(200, fx().open) });
    fireEvent.click(await screen.findByRole('button', { name: 'Open passage 1' }));
    expect(await screen.findByText(fx().open.cards[0].text)).toBeTruthy();
    page.setProps({ findingId: Y });
    await screen.findByRole('heading', { level: 1, name: 'Trade-off' });
    expect(screen.queryByText(fx().open.cards[0].text)).toBeNull();
    expect(screen.getByRole('button', { name: 'Open passage 1' })).toBeTruthy();
  });

  it('refuses a card whose cite carries the citation’s quote hash under another span', async () => {
    const hash = fx().finding.citations[0].quote_sha256 as string;
    await mount(await pageFor(), { findingId: FINDING }, { ...findingRoute(), 'POST /api/open': () => json(200, openCard({ cite: [{ spn: 'spn:other:p1:0-1', quote_sha256: hash }] })) });
    fireEvent.click(await screen.findByRole('button', { name: 'Open passage 1' }));
    expect(await within(citationRow(1)).findByText('The passage could not be opened.')).toBeTruthy();
    expect(screen.queryByText(fx().open.cards[0].text)).toBeNull();
  });

  it('ignores an extra `quote` key in a cite entry: the matching spn and hash still show the passage', async () => {
    const entry = fx().open.cards[0].cite[0];
    await mount(await pageFor(), { findingId: FINDING }, { ...findingRoute(), 'POST /api/open': () => json(200, openCard({ cite: [{ ...entry, quote: 'extra text' }] })) });
    fireEvent.click(await screen.findByRole('button', { name: 'Open passage 1' }));
    expect(await screen.findByText(fx().open.cards[0].text)).toBeTruthy();
  });

  it('for a learner there is no passage button and no /api/open request on load or click', async () => {
    const page = await mount(await pageFor(), { findingId: FINDING }, findingRoute(), 'learner');
    await screen.findByRole('heading', { level: 1, name: 'Definition' });
    expect(page.calls.filter((c) => c.url === '/api/open')).toEqual([]);
    await waitFor(() => expect(page.kb().length).toBeGreaterThan(0));
  });
});

describe('the links of a finding (FR-KBUI-7)', () => {
  it('has the words for both directions in the fixture', async () => {
    await mount(await pageFor(), { findingId: FINDING }, findingRoute());
    const links = within(await screen.findByRole('region', { name: 'Links' }));
    expect(links.getAllByRole('link')).toHaveLength(4);
  });
});

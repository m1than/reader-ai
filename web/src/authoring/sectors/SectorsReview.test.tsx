// @trace FR-AUTHORING-2 FR-AUTHORING-12
// The G1 screen's read (WEB-AUTHORING FR-AUTHORING-2): the approved view and the newest proposal, rendered apart; the
// titles come from the membership in ordinal order; a stale proposal is judged by set union against the membership.
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { apiError, fakePort, member, proposal } from '../testkit';
import { SectorsReview } from './SectorsReview';

afterEach(cleanup);

const MEMBERS = [member('L01', 'w01', 'Intro to loops'), member('L02', 'w02', 'Fixture lesson W02')];
const approved = { version: 1, sectors: [{ id: 'basics', title: 'Basics', lessons: ['L01', 'L02'] }], approved_at: '2026-12-07T10:00:00Z' };

const mount = (port: ReturnType<typeof fakePort>) => render(<SectorsReview courseId="c-fixture" port={port} />);

describe('the G1 read (FR-AUTHORING-2)', () => {
  it('shows "No approved sectors yet" when nothing is approved, then the newest proposal', async () => {
    const port = fakePort({ sectors: async () => ({ approved: null, proposals: [proposal()], lessons: MEMBERS }) });
    mount(port);
    expect(await screen.findByText('No approved sectors yet')).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Proposed sectors' })).toBeTruthy();
  });

  it('renders the approved view and a newer proposal as two separate parts', async () => {
    const port = fakePort({ sectors: async () => ({ approved, proposals: [proposal({ id: 'p-2' })], lessons: MEMBERS }) });
    mount(port);
    const approvedPart = await screen.findByRole('region', { name: 'Approved sectors' });
    expect(within(approvedPart).getByText('Basics')).toBeTruthy();
    expect(within(approvedPart).getByText('Version 1')).toBeTruthy();
    const proposed = screen.getByRole('region', { name: 'Proposed sectors' });
    expect(within(proposed).queryByText('Version 1')).toBeNull();
  });

  it('names the lessons of a sector by their membership titles, in membership order', async () => {
    const reversed = [MEMBERS[1]!, MEMBERS[0]!];
    const port = fakePort({ sectors: async () => ({ approved, proposals: [], lessons: reversed }) });
    mount(port);
    const approvedPart = await screen.findByRole('region', { name: 'Approved sectors' });
    const items = within(approvedPart).getAllByRole('listitem').map((li) => li.textContent);
    expect(items).toEqual(['Fixture lesson W02', 'Intro to loops']);
  });

  it('keeps a missing lesson id in its place: after the id before it in the sector list', async () => {
    const withGap = { version: 1, sectors: [{ id: 'basics', title: 'Basics', lessons: ['L01', 'L09', 'L02'] }], approved_at: approved.approved_at };
    const port = fakePort({ sectors: async () => ({ approved: withGap, proposals: [], lessons: MEMBERS }) });
    mount(port);
    const approvedPart = await screen.findByRole('region', { name: 'Approved sectors' });
    const items = within(approvedPart).getAllByRole('listitem').map((li) => li.textContent);
    expect(items).toEqual(['Intro to loops', 'A lesson no longer in this course', 'Fixture lesson W02']);
  });

  it('shows a lesson id with no membership entry as "A lesson no longer in this course", without its id', async () => {
    const port = fakePort({ sectors: async () => ({ approved, proposals: [], lessons: [MEMBERS[1]!] }) });
    mount(port);
    expect(await screen.findByText('A lesson no longer in this course')).toBeTruthy();
    expect(screen.queryByText('L01')).toBeNull();
  });

  it('judges staleness by set union: a reordered proposal with equal sets is not stale, a missing or an extra id is', async () => {
    const reordered = proposal({ id: 'same', sectors: [{ id: 'a', title: 'A', lessons: ['L02'] }, { id: 'b', title: 'B', lessons: ['L01'] }] });
    const missing = proposal({ id: 'miss', sectors: [{ id: 'a', title: 'A', lessons: ['L01'] }] });
    const extra = proposal({ id: 'extra', sectors: [{ id: 'a', title: 'A', lessons: ['L01', 'L02', 'L09'] }] });
    const stale = (p: ReturnType<typeof proposal>) =>
      mount(fakePort({ sectors: async () => ({ approved: null, proposals: [p], lessons: MEMBERS }) }));
    stale(reordered);
    await screen.findByRole('button', { name: 'Approve' });
    expect((screen.getByRole('button', { name: 'Approve' }) as HTMLButtonElement).disabled).toBe(false);
    cleanup();
    stale(missing);
    await screen.findByText('The lessons changed after this proposal; propose again.');
    cleanup();
    stale(extra);
    await screen.findByText('The lessons changed after this proposal; propose again.');
  });

  it('an archived course answers 409 lesson_inactive: the archived text and no control', async () => {
    const port = fakePort({
      sectors: async () => {
        throw apiError(409, 'lesson_inactive');
      },
    });
    mount(port);
    expect(await screen.findByText('This course is archived; sectors cannot change.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Propose sectors' })).toBeNull();
  });

  it('sends no request to any other route', async () => {
    const port = fakePort({ sectors: async () => ({ approved: null, proposals: [], lessons: MEMBERS }) });
    mount(port);
    await waitFor(() => expect(screen.getByText('No approved sectors yet')).toBeTruthy());
    expect(port.calls).toEqual(['sectors c-fixture']);
  });
});

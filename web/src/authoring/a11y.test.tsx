// @trace FR-AUTHORING-14
// Accessibility (WEB-AUTHORING FR-AUTHORING-14): a disabled decision control names its reason through
// aria-describedby; an enabled one has no reason line; the confirm dialogs keep focus inside and return it on close.
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { SectorsReview } from './sectors/SectorsReview';
import { fakePort, member, proposal } from './testkit';

afterEach(cleanup);

const MEMBERS = [member('L01', 'w01', 'Intro'), member('L02', 'w02', 'Fixture lesson W02')];

describe('decision reasons (FR-AUTHORING-14)', () => {
  it('an enabled Approve has no reason line, and no aria-describedby', async () => {
    render(<SectorsReview courseId="c-fixture" port={fakePort({ sectors: async () => ({ approved: null, proposals: [proposal()], lessons: MEMBERS }) })} />);
    const approve = await screen.findByRole('button', { name: 'Approve' });
    expect((approve as HTMLButtonElement).disabled).toBe(false);
    expect(approve.getAttribute('aria-describedby')).toBeNull();
  });

  it('a disabled Approve is linked to its visible reason', async () => {
    const stale = proposal({ sectors: [{ id: 'a', title: 'A', lessons: ['L01'] }] });
    render(<SectorsReview courseId="c-fixture" port={fakePort({ sectors: async () => ({ approved: null, proposals: [stale], lessons: MEMBERS }) })} />);
    const approve = await screen.findByRole('button', { name: 'Approve' });
    const id = approve.getAttribute('aria-describedby');
    expect(id).toBeTruthy();
    expect(document.getElementById(id!)?.textContent).toBe('The lessons changed after this proposal; propose again.');
  });
});

describe('dialogs (FR-AUTHORING-14)', () => {
  it('the Propose confirm keeps focus inside and returns it to the control on close', async () => {
    render(<SectorsReview courseId="c-fixture" port={fakePort({ sectors: async () => ({ approved: null, proposals: [proposal()], lessons: MEMBERS }) })} />);
    const control = await screen.findByRole('button', { name: 'Propose sectors' });
    fireEvent.click(control);
    const dialog = await screen.findByRole('dialog');
    await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(document.activeElement).toBe(control));
  });
});

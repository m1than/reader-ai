// @trace FR-AUTHORING-12 INV-AUTHORING-2
// Loading, error, empty and not-found states (WEB-AUTHORING FR-AUTHORING-12): each read has its states; a failed read
// after an earlier success keeps the earlier state marked "may be out of date" and disables every decision control.
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { SectorsReview } from './sectors/SectorsReview';
import { LessonReview } from './review/LessonReview';
import { apiError, EMPTY, fakePort, member, proposal, run } from './testkit';

afterEach(cleanup);

const MEMBERS = [member('L01', 'w01', 'Intro'), member('L02', 'w02', 'Fixture lesson W02')];

describe('G1 states', () => {
  it('loading is a status line; an error is an alert whose Try again re-reads', async () => {
    let fail = true;
    const port = fakePort({
      sectors: async () => {
        if (fail) throw apiError(500, 'internal');
        return { approved: null, proposals: [], lessons: MEMBERS };
      },
    });
    render(<SectorsReview courseId="c-fixture" port={port} />);
    expect(screen.getByRole('status').textContent).toMatch(/Loading/);
    const alert = await screen.findByRole('alert');
    fail = false;
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(screen.getByText('No approved sectors yet')).toBeTruthy());
    expect(port.calls.filter((c) => c.startsWith('sectors')).length).toBeGreaterThanOrEqual(2);
  });

  it('an empty read shows the no-proposal line', async () => {
    render(<SectorsReview courseId="c-fixture" port={fakePort({ sectors: async () => EMPTY })} />);
    expect(await screen.findByText('No proposal yet.')).toBeTruthy();
  });

  it('a failed re-read after a decision keeps the earlier view "may be out of date" and disables Approve', async () => {
    let fail = false;
    const port = fakePort({
      sectors: async () => {
        if (fail) throw apiError(500, 'internal');
        return { approved: null, proposals: [proposal()], lessons: MEMBERS };
      },
      decide: async () => {
        fail = true;
        throw apiError(0, 'network');
      },
    });
    render(<SectorsReview courseId="c-fixture" port={port} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Reject' }));
    await waitFor(() => expect(screen.getByText('may be out of date', { exact: false })).toBeTruthy());
    expect((screen.getByRole('button', { name: 'Approve' }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe('G2 states', () => {
  it('loading is a status line; an error is an alert with Try again', async () => {
    const port = fakePort({
      run: async () => {
        throw apiError(500, 'internal');
      },
    });
    render(<LessonReview runId="run-1" port={port} />);
    expect(screen.getByRole('status').textContent).toMatch(/Loading/);
    expect(await screen.findByRole('alert')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy();
  });

  it('a failed re-read after a publish network error keeps the earlier state and disables Publish', async () => {
    let fail = false;
    const port = fakePort({
      run: async () => {
        if (fail) throw apiError(500, 'internal');
        return run({ g2_state: 'waiting' });
      },
      publish: async () => {
        fail = true;
        throw apiError(0, 'network');
      },
    });
    render(<LessonReview runId="run-1" port={port} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Publish this revision' }));
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Publish this revision' }));
    await waitFor(() => expect(screen.getByText('may be out of date', { exact: false })).toBeTruthy());
    expect((screen.getByRole('button', { name: 'Publish this revision' }) as HTMLButtonElement).disabled).toBe(true);
  });
});

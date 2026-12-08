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
// The shell's not-found view stands in for the page's notFound prop (FR-AUTHORING-4).
const NOT_FOUND_TEXT = 'Nothing lives at this address.';
const NOT_FOUND = <p>{NOT_FOUND_TEXT}</p>;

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

  it('a 404 on the read renders the not-found view, and no control', async () => {
    render(<SectorsReview courseId="c-fixture" port={fakePort({ sectors: async () => { throw apiError(404, 'not_found'); } })} notFound={NOT_FOUND} />);
    expect(await screen.findByText(NOT_FOUND_TEXT)).toBeTruthy();
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('a 404 on a propose renders the not-found view', async () => {
    const port = fakePort({
      sectors: async () => ({ approved: null, proposals: [], lessons: MEMBERS }),
      propose: async () => {
        throw apiError(404, 'not_found');
      },
    });
    render(<SectorsReview courseId="c-fixture" port={port} notFound={NOT_FOUND} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Propose sectors' }));
    expect(await screen.findByText(NOT_FOUND_TEXT)).toBeTruthy();
  });

  it('a 404 on a decision renders the not-found view', async () => {
    const port = fakePort({
      sectors: async () => ({ approved: null, proposals: [proposal()], lessons: MEMBERS }),
      decide: async () => {
        throw apiError(404, 'not_found');
      },
    });
    render(<SectorsReview courseId="c-fixture" port={port} notFound={NOT_FOUND} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Approve' }));
    expect(await screen.findByText(NOT_FOUND_TEXT)).toBeTruthy();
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
  it('a 404 on the run read renders the not-found view, and no control', async () => {
    const port = fakePort({
      run: async () => {
        throw apiError(404, 'not_found');
      },
    });
    render(<LessonReview runId="run-1" port={port} notFound={NOT_FOUND} />);
    expect(await screen.findByText(NOT_FOUND_TEXT)).toBeTruthy();
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('a 404 on publish renders the not-found view', async () => {
    const port = fakePort({
      run: async () => run({ g2_state: 'waiting' }),
      publish: async () => {
        throw apiError(404, 'not_found');
      },
    });
    render(<LessonReview runId="run-1" port={port} notFound={NOT_FOUND} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Publish this revision' }));
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Publish this revision' }));
    expect(await screen.findByText(NOT_FOUND_TEXT)).toBeTruthy();
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('an empty run (no step yet) shows its status line and no review block', async () => {
    render(<LessonReview runId="run-1" port={fakePort({ run: async () => run({ state: 'running', steps: [], g2_state: null, g2: null }) })} />);
    // describeRun's running copy with an empty stage: "Compiling: " followed by the (absent) stage name.
    expect((await screen.findByRole('status')).textContent).toBe('Compiling: ');
    expect(screen.queryByRole('button', { name: 'Publish this revision' })).toBeNull();
  });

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

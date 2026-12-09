// @trace FR-AUTHORING-8 INV-AUTHORING-1 INV-AUTHORING-4
// G2 publish (WEB-AUTHORING FR-AUTHORING-8): the confirm dialog comes before any request; Cancel and Escape post
// nothing; one POST per confirm; a 200 (and a repeat) shows Published with the answer's sha; the 409 codes re-read; a
// network error re-reads before any second POST.
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { apiError, fakePort, run, settle } from '../testkit';
import type { AuthoringPort } from '../api';
import { LessonReview } from './LessonReview';

afterEach(cleanup);

const SHA = 'a'.repeat(64);
const waiting = () => run({ run_id: 'run-1', state: 'converged', g2_state: 'waiting' });

// Green note 2026-12-08 (code review round 1) in WEB-AUTHORING.yaml: the publish override is typed as the port's method.
const mountWaiting = (publish: AuthoringPort['publish']) => {
  const port = fakePort({ run: async () => waiting(), publish });
  render(<LessonReview runId="run-1" port={port} />);
  return port;
};
const openConfirm = async () => {
  fireEvent.click(await screen.findByRole('button', { name: 'Publish this revision' }));
  return screen.findByRole('dialog');
};

describe('publish confirm (FR-AUTHORING-8)', () => {
  it('opens the dialog before any request, and names the lesson and the change of the learner view', async () => {
    const port = mountWaiting(async () => ({ published_sha256: SHA }));
    const dialog = await openConfirm();
    expect(within(dialog).getByText(/Fixture lesson|lesson w02/i)).toBeTruthy();
    expect(within(dialog).getByText(/learner.?s view changes to this revision/i)).toBeTruthy();
    expect(port.calls.filter((c) => c.startsWith('publish'))).toEqual([]);
  });

  it('Cancel and Escape post nothing and return focus to the control', async () => {
    const port = mountWaiting(async () => ({ published_sha256: SHA }));
    const control = await screen.findByRole('button', { name: 'Publish this revision' });
    fireEvent.click(control);
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(document.activeElement).toBe(control);
    fireEvent.click(control);
    fireEvent.keyDown(await screen.findByRole('dialog'), { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(port.calls.filter((c) => c.startsWith('publish'))).toEqual([]);
  });

  it('one POST per confirm, disabled while in flight', async () => {
    const port = mountWaiting(() => new Promise(() => undefined));
    const dialog = await openConfirm();
    const confirm = within(dialog).getByRole('button', { name: 'Publish this revision' });
    fireEvent.click(confirm);
    fireEvent.click(confirm);
    await waitFor(() => expect((within(dialog).getByRole('button', { name: 'Publish this revision' }) as HTMLButtonElement).disabled).toBe(true));
    expect(port.calls.filter((c) => c.startsWith('publish'))).toEqual(['publish run-1']);
  });

  it('a 200 shows Published with the sha from that answer; a repeat 200 shows it again', async () => {
    let n = 0;
    const publish = async () => {
      n += 1;
      return { published_sha256: SHA };
    };
    const first = mountWaiting(publish);
    fireEvent.click(within(await openConfirm()).getByRole('button', { name: 'Publish this revision' }));
    expect(await screen.findByText(new RegExp(`Published.*${SHA.slice(0, 8)}`))).toBeTruthy();
    expect(first.calls.filter((c) => c.startsWith('run ')).length).toBeGreaterThanOrEqual(2); // the re-read after 200
    cleanup();
    // The repeat: the run still reads as waiting (another page, or a retry after a lost answer), so the second 200 is shown.
    const second = mountWaiting(publish);
    fireEvent.click(within(await openConfirm()).getByRole('button', { name: 'Publish this revision' }));
    expect(await screen.findByText(new RegExp(`Published.*${SHA.slice(0, 8)}`))).toBeTruthy();
    expect(second.calls.filter((c) => c.startsWith('publish'))).toEqual(['publish run-1']);
    expect(n).toBe(2);
  });

  it('409 not_publishable, stale and not_finished re-read, and the re-read shows the state the server now reports', async () => {
    for (const code of ['not_publishable', 'stale', 'not_finished']) {
      let answered = false;
      const port = fakePort({
        run: async () =>
          answered
            ? run({ run_id: 'run-1', state: 'converged', g2_state: 'not_publishable', g2: { publishable: false, failing: [], blocking_open: 0 } })
            : waiting(),
        publish: async () => {
          answered = true;
          throw apiError(409, code);
        },
      });
      render(<LessonReview runId="run-1" port={port} />);
      fireEvent.click(within(await openConfirm()).getByRole('button', { name: 'Publish this revision' }));
      expect(await screen.findByText('The review did not pass, so this revision cannot be published.')).toBeTruthy();
      expect(port.calls.filter((c) => c.startsWith('publish'))).toEqual(['publish run-1']);
      expect((screen.getByRole('button', { name: 'Publish this revision' }) as HTMLButtonElement).disabled).toBe(true);
      cleanup();
    }
  });

  it('409 lesson_inactive says the lesson cannot be published and disables Publish', async () => {
    mountWaiting(async () => {
      throw apiError(409, 'lesson_inactive');
    });
    fireEvent.click(within(await openConfirm()).getByRole('button', { name: 'Publish this revision' }));
    expect(await screen.findByText('This lesson is skipped or its course archived; it cannot be published.')).toBeTruthy();
    expect(((await screen.findByRole('button', { name: 'Publish this revision' })) as HTMLButtonElement).disabled).toBe(true);
  });

  it('a network error re-reads before anything else and posts no second time while the run is still waiting', async () => {
    const port = mountWaiting(async () => {
      throw apiError(0, 'network');
    });
    fireEvent.click(within(await openConfirm()).getByRole('button', { name: 'Publish this revision' }));
    await settle();
    await waitFor(() => expect(port.calls.filter((c) => c.startsWith('run ')).length).toBeGreaterThanOrEqual(2));
    expect(port.calls.filter((c) => c.startsWith('publish'))).toHaveLength(1);
  });
});

// @trace FR-AUTHORING-8
// The stale rule (WEB-AUTHORING FR-AUTHORING-8): a run whose g2_state is stale links the lesson's newer run, or says
// the lesson changed and links to compile again when the newest run is this one. The screen never compares shas.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { apiError, fakePort, run } from '../testkit';
import { LessonReview } from './LessonReview';

// A fake EventSource so a test can fire the open event that re-reads the screen (the live hook's wake-up).
class FakeEventSource extends EventTarget {
  static instances: FakeEventSource[] = [];
  readyState = 1;
  constructor(readonly url: string) {
    super();
    FakeEventSource.instances.push(this);
  }
  close() {
    this.readyState = 2;
  }
}

beforeEach(() => {
  FakeEventSource.instances = [];
  vi.stubGlobal('EventSource', FakeEventSource);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const stale = () => run({ run_id: 'run-1', lesson_id: 'w02', state: 'converged', g2_state: 'stale' });

describe('a stale run (FR-AUTHORING-8)', () => {
  it('links "Review the newer compile" when the lesson has a newer run', async () => {
    const port = fakePort({
      run: async () => stale(),
      latestCompile: async () => run({ run_id: 'run-2', state: 'running', g2_state: null }),
    });
    render(<LessonReview runId="run-1" port={port} />);
    const link = await waitFor(() => screen.getByRole('link', { name: 'Review the newer compile' }));
    expect(link.getAttribute('href')).toBe('/compiles/run-2/review');
    expect(screen.queryByRole('button', { name: 'Publish this revision' })).toBeNull();
  });

  it('a failed read of the newest run shows the error state, and Try again re-reads it (FR-AUTHORING-12)', async () => {
    let fail = true;
    const port = fakePort({
      run: async () => stale(),
      latestCompile: async () => {
        if (fail) throw new Error('network');
        return run({ run_id: 'run-2', state: 'running', g2_state: null });
      },
    });
    render(<LessonReview runId="run-1" port={port} />);
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('The run could not be read.');
    fail = false;
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('link', { name: 'Review the newer compile' })).toBeTruthy();
  });

  it('a 404 on the latest-run read is the generic error with Try again, not the not-found view', async () => {
    const port = fakePort({
      run: async () => stale(),
      latestCompile: async () => {
        throw apiError(404, 'not_found');
      },
    });
    render(<LessonReview runId="run-1" port={port} notFound={<p>NOT-FOUND-VIEW</p>} />);
    const alert = await screen.findByRole('alert');
    expect(within(alert).getByRole('button', { name: 'Try again' })).toBeTruthy();
    expect(screen.queryByText('NOT-FOUND-VIEW')).toBeNull();
  });

  it('every re-read of a stale run reads the newest run again: the latest-run count grows on each re-read', async () => {
    const port = fakePort({
      run: async () => stale(),
      latestCompile: async () => run({ run_id: 'run-2', state: 'running', g2_state: null }),
    });
    render(<LessonReview runId="run-1" port={port} />);
    await screen.findByRole('link', { name: 'Review the newer compile' });
    const latest = () => port.calls.filter((c) => c.startsWith('latestCompile')).length;
    expect(latest()).toBe(1);
    for (const expected of [2, 3]) {
      await act(async () => {
        FakeEventSource.instances[0]!.dispatchEvent(new Event('open'));
      });
      await waitFor(() => expect(port.calls.filter((c) => c.startsWith('run ')).length).toBe(expected));
      await waitFor(() => expect(latest()).toBe(expected));
    }
  });

  it('says the lesson changed after this compile and links to compile again when the newest run is this one', async () => {
    const port = fakePort({ run: async () => stale(), latestCompile: async () => run({ run_id: 'run-1', g2_state: 'stale' }) });
    render(<LessonReview runId="run-1" port={port} />);
    expect(await screen.findByText('The lesson changed after this compile; compile again.')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Open the lesson to compile' }).getAttribute('href')).toBe('/lessons/w02');
  });
});

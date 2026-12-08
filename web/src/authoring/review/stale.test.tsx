// @trace FR-AUTHORING-8
// The stale rule (WEB-AUTHORING FR-AUTHORING-8): a run whose g2_state is stale links the lesson's newer run, or says
// the lesson changed and links to compile again when the newest run is this one. The screen never compares shas.
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { fakePort, run } from '../testkit';
import { LessonReview } from './LessonReview';

afterEach(cleanup);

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

  it('says the lesson changed after this compile and links to compile again when the newest run is this one', async () => {
    const port = fakePort({ run: async () => stale(), latestCompile: async () => run({ run_id: 'run-1', g2_state: 'stale' }) });
    render(<LessonReview runId="run-1" port={port} />);
    expect(await screen.findByText('The lesson changed after this compile; compile again.')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Open the lesson to compile' }).getAttribute('href')).toBe('/lessons/w02');
  });
});

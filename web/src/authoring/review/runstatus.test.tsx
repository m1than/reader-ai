// @trace FR-AUTHORING-7 FR-AUTHORING-9
// The G2 screen's run status line (WEB-AUTHORING FR-AUTHORING-7): it renders the screen's own run, never the lesson's
// latest run, mounts no CompileControl and makes no /api/lessons/<id>/compile request.
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { fakePort, run, settle } from '../testkit';
import { LessonReview } from './LessonReview';

afterEach(cleanup);

describe('the status line of $runId (FR-AUTHORING-7)', () => {
  it('shows the stopped run text of $runId, the lesson link in place of Retry, and asks for no latest run', async () => {
    const stopped = run({
      run_id: 'run-old',
      lesson_id: 'w02',
      state: 'stage_failed',
      steps: [
        { step: 1, stage: 'draft' },
        { step: 2, stage: 'fact_check', status: 'dead' },
      ],
      error: 'provider_missing',
      g2_state: null,
      g2: null,
      latest_sha256: null,
    });
    const port = fakePort({
      run: async () => stopped,
      // The lesson's newest run is a running one: it must not be shown here.
      latestCompile: async () => run({ run_id: 'run-new', state: 'running', g2_state: null }),
    });
    render(<LessonReview runId="run-old" port={port} />);
    expect(await screen.findByText('Compile stopped at checking facts. No AI provider is connected for your account. Connect one, then retry.')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Open the lesson to compile' }).getAttribute('href')).toBe('/lessons/w02');
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull();
    expect(screen.queryByText('Compiling: drafting')).toBeNull();
    await settle();
    expect(port.calls.filter((c) => c.startsWith('latestCompile'))).toEqual([]);
    await waitFor(() => expect(port.calls).toContain('run run-old'));
    expect(document.querySelector('.compile-control')).toBeNull();
  });
});

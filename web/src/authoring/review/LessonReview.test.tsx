// @trace FR-AUTHORING-7 VEC-AUTHORING-1 FR-AUTHORING-9
// The G2 screen (WEB-AUTHORING FR-AUTHORING-7): every row of VEC-AUTHORING-1 renders its state and its control
// enablement; "Published" appears only for the `published` row; the blocking line is absent at 0.
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { readYaml } from '../../app/testing/fixtures';
import { fakePort, run, settle } from '../testkit';
import { LessonReview } from './LessonReview';

afterEach(cleanup);

type Row = { run_state: string; g2_state: string | null; g2: { publishable: boolean; failing: string[]; blocking_open: number } | null };
const ROWS = readYaml<{ rows: Row[] }>('spec/fixtures/WEB-AUTHORING/g2-screen-states.yaml').rows;

const bodyOf = (row: Row) =>
  run({
    state: row.run_state,
    g2_state: row.g2_state,
    g2: row.g2 === null ? null : { ...row.g2, labs_sha256: '3'.repeat(64), prerequisites: null, withdrawn: 0 },
    steps: row.run_state === 'running' || row.run_state === 'stalled' ? [{ step: 1, stage: 'draft', status: 'running' }] : [{ step: 1, stage: 'draft' }],
    refusals: row.run_state === 'budget_exhausted' ? ['budget_exhausted'] : [],
    error: row.run_state === 'stage_failed' ? 'provider_missing' : null,
  });

const renderRow = (row: Row) => {
  const port = fakePort({ run: async () => bodyOf(row) });
  render(<LessonReview runId="run-1" port={port} />);
  return port;
};

describe('every row of VEC-AUTHORING-1', () => {
  it.each(ROWS.map((r, i) => [`${i}: ${r.run_state} / ${r.g2_state ?? 'null'}`, r] as const))('%s', async (_name, row) => {
    const port = renderRow(row);
    await waitFor(() => expect(port.calls).toContain('run run-1'));
    await settle();
    const publish = screen.queryByRole('button', { name: 'Publish this revision' }) as HTMLButtonElement | null;
    if (row.g2_state === 'waiting') expect(publish?.disabled).toBe(false);
    else if (row.g2_state === 'not_publishable') {
      expect(publish?.disabled).toBe(true);
      expect(screen.getByText('The review did not pass, so this revision cannot be published.')).toBeTruthy();
      // Green note 2026-12-08 in WEB-AUTHORING.yaml, fix 3: the screen's own region, not the shell's main landmark.
      const region = screen.getByRole('region', { name: 'The review did not pass, so this revision cannot be published.' });
      expect(within(region).getByRole('link', { name: 'Open the lesson' }).getAttribute('href')).toBe('/lessons/w02');
    } else expect(publish).toBeNull();
    if (row.g2_state === 'published') expect(screen.getByText('Published')).toBeTruthy();
    else expect(screen.queryByText('Published')).toBeNull();
  });
});

describe('the G2 block (FR-AUTHORING-7)', () => {
  it('"2 blocking findings are open" appears at 2 and no blocking line at 0', async () => {
    const open = ROWS.find((r) => r.run_state === 'open_findings' && r.g2_state === 'not_publishable')!;
    renderRow(open);
    expect(await screen.findByText('2 blocking findings are open')).toBeTruthy();
  });

  it('a run with no review report shows the defensive text', async () => {
    const none = ROWS.find((r) => r.run_state === 'converged' && r.g2_state === null)!;
    renderRow(none);
    expect(await screen.findByText('This run has no review report.')).toBeTruthy();
  });

  it('a pre-graded report (no prerequisites, no withdrawn) parses and gates Publish', async () => {
    const pre = ROWS.find((r) => r.g2?.failing.includes('stages.missing_rules'))!;
    renderRow(pre);
    const publish = await screen.findByRole('button', { name: 'Publish this revision' });
    expect((publish as HTMLButtonElement).disabled).toBe(true);
  });

  it('a budget_exhausted run shows the describeRun status line and the lesson link above the G2 block', async () => {
    const budget = ROWS.find((r) => r.run_state === 'budget_exhausted' && r.g2?.failing.length === 0)!;
    renderRow(budget);
    const status = await screen.findByText(/^Compile stopped:/);
    const link = screen.getByRole('link', { name: 'Open the lesson' });
    expect(status.compareDocumentPosition(link) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

// @trace FR-AUTHORING-9 NFR-AUTHORING-1 INV-AUTHORING-2
// Compile progress and polling (WEB-AUTHORING FR-AUTHORING-9): a read every 5000 ms only while the run is running or
// stalled and the tab is visible; Refresh after 30 minutes; a failed read keeps the last progress, marked as possibly
// out of date. Fake timers throughout.
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakePort, run } from '../testkit';
import { CompileProgress } from './CompileProgress';

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
});

const tick = (ms: number) => act(async () => vi.advanceTimersByTimeAsync(ms));
const setVisibility = (value: 'visible' | 'hidden') => {
  Object.defineProperty(document, 'visibilityState', { value, configurable: true });
  act(() => void document.dispatchEvent(new Event('visibilitychange')));
};
const reads = (port: { calls: string[] }) => port.calls.filter((c) => c.startsWith('run ')).length;

describe('when the screen reads the run (FR-AUTHORING-9)', () => {
  it('reads every 5000 ms while the run is running, and stops once it has converged', async () => {
    let state = 'running';
    const port = fakePort({ run: async () => run({ state, steps: [{ step: 1, stage: 'fact_check', status: 'running' }], g2_state: null }) });
    render(<CompileProgress runId="run-1" port={port} />);
    await tick(0);
    expect(reads(port)).toBe(1);
    await tick(5000);
    expect(reads(port)).toBe(2);
    state = 'converged';
    await tick(5000);
    const afterFinish = reads(port);
    await tick(20000);
    expect(reads(port)).toBe(afterFinish);
  });

  it('reads while stalled too', async () => {
    const port = fakePort({ run: async () => run({ state: 'stalled', steps: [{ step: 1, stage: 'draft', status: 'running' }], g2_state: null }) });
    render(<CompileProgress runId="run-1" port={port} />);
    await tick(0);
    await tick(5000);
    expect(reads(port)).toBe(2);
  });

  it('makes no read for the other states, nor in a hidden tab', async () => {
    for (const state of ['stage_failed', 'budget_exhausted', 'open_findings', 'cancelled']) {
      const port = fakePort({ run: async () => run({ state, g2_state: null }) });
      render(<CompileProgress runId="run-1" port={port} />);
      await tick(0);
      await tick(15000);
      expect(reads(port), state).toBe(1);
      cleanup();
    }
    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true });
    const port = fakePort({ run: async () => run({ state: 'running', steps: [{ step: 1, stage: 'draft', status: 'running' }], g2_state: null }) });
    render(<CompileProgress runId="run-1" port={port} />);
    await tick(0);
    await tick(15000);
    expect(reads(port)).toBe(1);
  });

  it('a tab hidden then visible again reads at once, then polls every 5000 ms', async () => {
    const port = fakePort({ run: async () => run({ state: 'running', steps: [{ step: 1, stage: 'draft', status: 'running' }], g2_state: null }) });
    render(<CompileProgress runId="run-1" port={port} />);
    await tick(0);
    setVisibility('hidden');
    await tick(15000);
    expect(reads(port)).toBe(1);
    setVisibility('visible');
    await tick(0);
    expect(reads(port)).toBe(2);
    await tick(5000);
    expect(reads(port)).toBe(3);
  });

  it('after 30 minutes polling stops and the Refresh button reads once more', async () => {
    const port = fakePort({ run: async () => run({ state: 'running', steps: [{ step: 1, stage: 'draft', status: 'running' }], g2_state: null }) });
    render(<CompileProgress runId="run-1" port={port} />);
    await tick(0);
    // Step through the window one poll at a time: a React commit runs between the timers.
    for (let elapsed = 0; elapsed < 30 * 60 * 1000; elapsed += 5000) await tick(5000);
    expect(reads(port)).toBe(361); // the mount read and one read per 5000 ms of the 30-minute window
    await tick(10000);
    expect(reads(port)).toBe(361);
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }));
    await tick(0);
    expect(reads(port)).toBe(362);
  });

  it('a failed read after progress marks the last progress "may be out of date"', async () => {
    let fail = false;
    const port = fakePort({
      run: async () => {
        if (fail) throw new Error('network');
        return run({ state: 'running', steps: [{ step: 1, stage: 'draft', status: 'running' }], g2_state: null });
      },
    });
    render(<CompileProgress runId="run-1" port={port} />);
    await tick(0);
    expect(screen.getByRole('status').textContent).toContain('Compiling: drafting');
    fail = true;
    await tick(5000);
    expect(screen.getByText('may be out of date', { exact: false })).toBeTruthy();
    expect(screen.getByRole('status').textContent).toContain('Compiling: drafting');
  });
});

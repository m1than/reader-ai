// @trace FR-AUTHORING-15 INV-AUTHORING-6
// Nothing sensitive leaves the page (WEB-AUTHORING FR-AUTHORING-15): during the G1, G2 and live flows, no title, sector
// name or event payload reaches console, storage or a beacon.
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SectorsReview } from './sectors/SectorsReview';
import { LessonReview } from './review/LessonReview';
import { fakePort, member, proposal, run } from './testkit';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const SECRET = 'Тайный заголовок XYZ-42';
const PAYLOAD = 'payload-secret-77';

const spies = () => {
  const sinks: unknown[][] = [];
  for (const name of ['log', 'info', 'warn', 'error', 'debug'] as const) vi.spyOn(console, name).mockImplementation((...args: unknown[]) => void sinks.push(args));
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation((k: string, v: string) => void sinks.push([k, v]));
  const beacon = vi.fn((_url: string, data?: unknown) => void sinks.push([data]));
  vi.stubGlobal('navigator', { ...navigator, sendBeacon: beacon });
  return { sinks };
};

const leaks = (sinks: unknown[][]) => sinks.flat().map((x) => JSON.stringify(x)).filter((s) => s.includes(SECRET) || s.includes(PAYLOAD));

describe('G1 and G2 flows leak no title (FR-AUTHORING-15)', () => {
  it('the G1 read and a decision send no title to console, storage or a beacon', async () => {
    const { sinks } = spies();
    const port = fakePort({
      sectors: async () => ({ approved: null, proposals: [proposal({ sectors: [{ id: 'a', title: SECRET, lessons: ['L01'] }] })], lessons: [member('L01', 'w01', SECRET)] }),
    });
    render(<SectorsReview courseId="c-fixture" port={port} />);
    await screen.findAllByText(SECRET);
    fireEvent.click(screen.getByRole('button', { name: 'Approve' }));
    await waitFor(() => expect(port.calls.some((c) => c.startsWith('decide'))).toBe(true));
    expect(leaks(sinks)).toEqual([]);
  });

  it('the G2 read and a publish send no title to console, storage or a beacon', async () => {
    const { sinks } = spies();
    const port = fakePort({ run: async () => run({ g2_state: 'waiting' }) });
    render(<LessonReview runId="run-1" port={port} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Publish this revision' }));
    fireEvent.click(within2(await screen.findByRole('dialog'), 'Publish this revision'));
    await waitFor(() => expect(port.calls.some((c) => c.startsWith('publish'))).toBe(true));
    expect(leaks(sinks)).toEqual([]);
  });

  it('a live event payload is never rendered, stored or logged', async () => {
    const { sinks } = spies();
    const sources: EventTarget[] = [];
    vi.stubGlobal(
      'EventSource',
      class extends EventTarget {
        constructor() {
          super();
          sources.push(this);
        }
        close() {}
      },
    );
    const port = fakePort({ sectors: async () => ({ approved: null, proposals: [], lessons: [] }) });
    render(<SectorsReview courseId="c-fixture" port={port} />);
    await screen.findByText('No proposal yet.');
    const source = sources[0]!;
    const payload = JSON.stringify({ id: 1, pos: 1, kind: 'pipeline.stage_done', created_at: '2026-12-08T09:00:00Z', payload: { note: PAYLOAD } });
    act(() => void source.dispatchEvent(new Event('open')));
    act(() => void source.dispatchEvent(new MessageEvent('pipeline.stage_done', { data: payload })));
    // The open and the stage event each re-read the screen: the mount read, then two more.
    await waitFor(() => expect(port.calls.filter((c) => c.startsWith('sectors'))).toHaveLength(3));
    expect(leaks(sinks)).toEqual([]);
    expect(document.body.textContent).not.toContain(PAYLOAD);
  });
});

// The dialog's own button shares the control's name; pick the one inside the dialog.
function within2(dialog: HTMLElement, name: string): HTMLElement {
  const found = Array.from(dialog.querySelectorAll('button')).find((b) => b.textContent === name);
  if (!found) throw new Error(`no button ${name} in the dialog`);
  return found;
}

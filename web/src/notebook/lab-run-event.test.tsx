// @trace FR-NOTEBOOK-5 FR-NOTEBOOK-16
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { readJson } from '../app/testing/fixtures';
import { load } from '../app/testing/load';

// Each Run of a lab cell in a lesson session posts lab_run; the execute request is never held back by the post (FR-NOTEBOOK-16).
// Green note 2026-12-08 (code review round 2, finding 8): the cases mount the lesson view, whose lab block and Run all are the
// production path, inside a LessonSessionContext (they exercised LabCell, a component mounted nowhere, before).
afterEach(cleanup);

const notebook = () => readJson<Record<string, unknown>>('spec/fixtures/WEB-NOTEBOOK/lesson-w01.ipynb');
const session = { session_id: 's1', session_kind: 'lesson', lesson_id: 'l1', revision_sha256: 'a'.repeat(64), diagram_roles: null, rules_version: 2, registry_version: 1, served: [] };

const fakeController = () => {
  const state = { cells: {}, slot: null, session: null, connection: 'none', resetting: false, resetFailed: false };
  return { run: vi.fn(), runAll: vi.fn(), interrupt: vi.fn(), reset: vi.fn(), retry: vi.fn(), dispose: vi.fn(), getState: () => state, subscribe: () => () => undefined };
};

const mount = async (postEvent: (event: unknown) => Promise<unknown>, open: typeof session | null = session) => {
  const { LessonSessionContext } = await import('./session-context');
  const { LessonView } = await load(() => import('./LessonView'));
  const controller = fakeController();
  render(
    <LessonSessionContext.Provider value={{ session: open as never, postEvent: postEvent as never }}>
      <LessonView notebook={notebook() as never} controller={controller as never} loadEditor={() => new Promise<never>(() => undefined)} />
    </LessonSessionContext.Provider>,
  );
  return controller;
};

describe('lab run event (FR-NOTEBOOK-16, FR-NOTEBOOK-5)', () => {
  it('a Run posts lab_run with the cell id once', async () => {
    const post = vi.fn(async () => ({ status: 'inserted' }));
    const controller = await mount(post);
    fireEvent.click(screen.getByRole('button', { name: /^run$/i }));
    expect(controller.run).toHaveBeenCalledTimes(1);
    expect(post).toHaveBeenCalledTimes(1);
    expect(post).toHaveBeenCalledWith(expect.objectContaining({ kind: 'lab_run', cell_id: 'w01-lab', session_id: 's1' }));
  });

  it('the execute request is sent while the post is still pending', async () => {
    const post = vi.fn(() => new Promise<never>(() => undefined));
    const controller = await mount(post);
    fireEvent.click(screen.getByRole('button', { name: /^run$/i }));
    expect(controller.run).toHaveBeenCalledTimes(1);
  });

  it('a failed post leaves the cell as it was and Run stays enabled', async () => {
    const post = vi.fn(async () => {
      throw new TypeError('offline');
    });
    const controller = await mount(post);
    fireEvent.click(screen.getByRole('button', { name: /^run$/i }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(controller.run).toHaveBeenCalledTimes(1);
    expect((screen.getByRole('button', { name: /^run$/i }) as HTMLButtonElement).disabled).toBe(false);
  });

  it('no event without a session', async () => {
    const post = vi.fn();
    const controller = await mount(post, null);
    fireEvent.click(screen.getByRole('button', { name: /^run$/i }));
    expect(controller.run).toHaveBeenCalledTimes(1);
    expect(post).not.toHaveBeenCalled();
  });

  it('Run all posts one lab_run per lab it starts', async () => {
    const post = vi.fn(async () => ({ status: 'inserted' }));
    const controller = await mount(post);
    fireEvent.click(screen.getByRole('button', { name: /run all/i }));
    expect(controller.runAll).toHaveBeenCalledTimes(1);
    const labs = (controller.runAll.mock.calls[0]?.[0] ?? []) as { id: string }[];
    expect(labs.length).toBeGreaterThan(0);
    expect(post.mock.calls.map((c) => (c as unknown as [{ kind: string; cell_id: string }])[0])).toEqual(labs.map((l) => expect.objectContaining({ kind: 'lab_run', cell_id: l.id })));
  });
});

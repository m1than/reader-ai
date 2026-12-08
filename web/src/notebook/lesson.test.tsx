// @trace FR-NOTEBOOK-1 FR-NOTEBOOK-2 FR-NOTEBOOK-3 FR-NOTEBOOK-7 FR-NOTEBOOK-9 INV-NOTEBOOK-2 VEC-NOTEBOOK-1
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { readJson } from '../app/testing/fixtures';
import { load } from '../app/testing/load';

afterEach(cleanup);

const notebook = () => readJson<Record<string, unknown>>('spec/fixtures/WEB-NOTEBOOK/lesson-w01.ipynb');
const lessons = () => readJson<{ lesson: { lesson: Record<string, unknown> } }>('spec/fixtures/WEB-UI/lessons.json');

const fakeController = (overrides: Record<string, unknown> = {}) => {
  const listeners = new Set<() => void>();
  const state = { cells: {} as Record<string, unknown>, slot: null, session: null, connection: 'none', resetting: false, resetFailed: false, ...overrides };
  return {
    run: vi.fn(),
    runAll: vi.fn(),
    interrupt: vi.fn(),
    reset: vi.fn(),
    retry: vi.fn(),
    dispose: vi.fn(),
    getState: () => state,
    subscribe: (fn: () => void) => {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
  };
};

const view = async (nb = notebook(), overrides: Record<string, unknown> = {}) => {
  const { LessonView } = await load(() => import('./LessonView'));
  expect(LessonView).toBeTypeOf('function');
  const controller = fakeController(overrides);
  // Design pass (FR-NOTEBOOK-9): the CodeMirror chunk is held pending, so these tests drive the fallback text area.
  const props = { notebook: nb as never, controller: controller as never, loadEditor: () => new Promise<never>(() => undefined) };
  render(<LessonView {...(props as Parameters<typeof LessonView>[0])} />);
  return controller;
};

describe('lesson view (FR-NOTEBOOK-1)', () => {
  it('loads metadata, then the latest revision, and renders every cell with its kind label', async () => {
    const { AppRoot } = await load(() => import('../app/AppRoot'));
    expect(AppRoot).toBeTypeOf('function');
    const sha = String(lessons().lesson.lesson.latest_sha256);
    const urls: string[] = [];
    const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200, headers: { 'Content-Type': 'application/json' } });
    const fetchFn = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      urls.push(url);
      if (url === '/api/me') return json({ id: '0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10', handle: 'ivan', role: 'owner', display_name: 'Ivan', consent: { evaluation: true, tuning: false } });
      if (url === '/api/lessons/w01') return json(lessons().lesson);
      if (url === `/api/lessons/w01/revisions/${sha}`) return json(notebook());
      return new Response(null, { status: 404 });
    });
    await act(async () => {
      render(<AppRoot initialPath="/lessons/w01" fetch={fetchFn as unknown as typeof fetch} navigateAway={vi.fn()} />);
    });
    // The heading also appears in the lesson contents (FR-NOTEBOOK-11); the cell renders it as an h2.
    await waitFor(() => expect(screen.getByText('Digests', { selector: 'h2' })).toBeTruthy());
    expect(urls).toEqual(expect.arrayContaining(['/api/lessons/w01', `/api/lessons/w01/revisions/${sha}`]));
    // Design pass: explanation cells carry no label; open, lab and recall cells are named by their callout, block
    // header and deck heading.
    const labels = [...document.querySelectorAll('.cell-kind')].map((e) => e.textContent);
    for (const label of ['diagnostic', 'reading route', 'what changed', 'erratum', 'trade-off', 'notes']) expect(labels, label).toContain(label);
    for (const label of ['explanation', 'lab', 'recall', 'open question']) expect(labels, label).not.toContain(label);
    expect(screen.getByText('Open question')).toBeTruthy();
    expect(screen.getByText(/^Python · Lab 1$/)).toBeTruthy();
    expect(screen.getByRole('heading', { name: /^Recall cards \(\d+\)$/ })).toBeTruthy();
  });

  it('shows "not published yet" when latest_sha256 is null and requests no revision', async () => {
    const { AppRoot } = await load(() => import('../app/AppRoot'));
    expect(AppRoot).toBeTypeOf('function');
    const urls: string[] = [];
    const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200, headers: { 'Content-Type': 'application/json' } });
    const fetchFn = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      urls.push(url);
      if (url === '/api/me') return json({ id: '0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10', handle: 'ivan', role: 'owner', display_name: 'Ivan', consent: { evaluation: true, tuning: false } });
      return json({ lesson: { ...lessons().lesson.lesson, lesson_id: 'w02', latest_sha256: null }, revisions: [] });
    });
    await act(async () => {
      render(<AppRoot initialPath="/lessons/w02" fetch={fetchFn as unknown as typeof fetch} navigateAway={vi.fn()} />);
    });
    // Design pass: the sentence and the chip both say it; the chip's text is exact.
    await waitFor(() => expect(screen.getByText('Not published yet')).toBeTruthy());
    expect(urls.filter((u) => u.includes('/revisions/'))).toEqual([]);
  });

  it('renders an unknown kind without a label', async () => {
    const nb = notebook() as { cells: Array<Record<string, unknown>> };
    nb.cells = [{ cell_type: 'markdown', id: 'u', metadata: { reader: { kind: 'mystery' } }, source: 'plain text' }];
    await view(nb as never);
    expect(screen.getByText('plain text')).toBeTruthy();
    expect(screen.queryByText('mystery')).toBeNull();
  });
});

describe('references and open findings (FR-NOTEBOOK-2, FR-NOTEBOOK-3)', () => {
  it('shows the sources under the explain cell, one per material, and links only https', async () => {
    await view();
    const cell = document.querySelector('[data-cell-id="w01-explain"]') as HTMLElement;
    const refs = within(cell).getByRole('list', { name: /sources/i });
    expect(within(refs).getAllByRole('listitem')).toHaveLength(4);
    expect(within(refs).getByText('Fixture material, pp. 12, 14')).toBeTruthy();
    expect(within(refs).getByRole('link', { name: 'en.wikipedia.org/wiki/Birthday_attack' }).getAttribute('rel')).toBe('noopener noreferrer');
    expect(within(refs).queryByRole('link', { name: /javascript/ })).toBeNull();
    const erratum = document.querySelector('[data-cell-id="w01-erratum"]') as HTMLElement;
    expect(within(erratum).getByText('The bound is 2^(n/2), not 2^n.')).toBeTruthy();
  });

  it('marks the G2 open cell and counts open findings in the header', async () => {
    await view();
    const open = document.querySelector('[data-cell-id="w01-open"]') as HTMLElement;
    expect(within(open).getByText('Not yet confirmed by the source:')).toBeTruthy();
    expect(within(open).getByText('claim not confirmed by fact-check')).toBeTruthy();
    const link = screen.getByRole('link', { name: /1 open finding/i });
    expect(link.getAttribute('href')).toBe('#cell-w01-open');
  });
});

describe('controls and editing (FR-NOTEBOOK-7, FR-NOTEBOOK-9)', () => {
  it('Run sends the edited code; Revert restores the revision source', async () => {
    const controller = await view();
    const editor = screen.getByRole('textbox', { name: 'Lab 1 code' }) as HTMLTextAreaElement;
    fireEvent.change(editor, { target: { value: 'print(2)' } });
    fireEvent.click(screen.getByRole('button', { name: /^run$/i }));
    expect(controller.run).toHaveBeenCalledWith('w01-lab', 'print(2)');
    fireEvent.click(screen.getByRole('button', { name: /revert/i }));
    expect((screen.getByRole('textbox', { name: 'Lab 1 code' }) as HTMLTextAreaElement).value).toContain('hashlib.sha256');
  });

  it('Tab inserts four spaces and Shift+Enter runs', async () => {
    const controller = await view();
    const editor = screen.getByRole('textbox', { name: 'Lab 1 code' }) as HTMLTextAreaElement;
    fireEvent.change(editor, { target: { value: 'x' } });
    editor.setSelectionRange(0, 0);
    fireEvent.keyDown(editor, { key: 'Tab' });
    expect(editor.value).toBe('    x');
    fireEvent.keyDown(editor, { key: 'Enter', shiftKey: true });
    expect(controller.run).toHaveBeenCalledWith('w01-lab', '    x');
  });

  it('Reset asks for confirmation that names every open lesson, then resets', async () => {
    const controller = await view();
    // Design pass (FR-NOTEBOOK-7): Reset kernel is an item of the toolbar's More menu.
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'More lesson actions' }));
    });
    await act(async () => {
      fireEvent.click(await screen.findByRole('menuitem', { name: /reset kernel/i }));
    });
    const dialog = await screen.findByRole('dialog');
    expect(dialog.textContent).toMatch(/every open lesson/i);
    expect(controller.reset).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole('button', { name: /^reset$/i }));
    expect(controller.reset).toHaveBeenCalledTimes(1);
  });

  it('disables Run, Shift+Enter and Run all while a reset runs', async () => {
    const controller = await view(notebook(), { resetting: true });
    expect((screen.getByRole('button', { name: /^run$/i }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole('button', { name: /run all/i }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.keyDown(screen.getByRole('textbox', { name: 'Lab 1 code' }), { key: 'Enter', shiftKey: true });
    expect(controller.run).not.toHaveBeenCalled();
  });

  it('offers Retry reset after a failed reset', async () => {
    const controller = await view(notebook(), { resetFailed: true });
    fireEvent.click(screen.getByRole('button', { name: /retry reset/i }));
    expect(controller.reset).toHaveBeenCalledTimes(1);
  });
});

describe('untrusted text stays text (INV-NOTEBOOK-2)', () => {
  it('canary markup in titles, reasons and outputs is literal text', async () => {
    const canary = '<img src=x onerror=alert(1)>';
    const nb = notebook() as { cells: Array<Record<string, unknown>> };
    nb.cells = [
      {
        cell_type: 'markdown', id: 'e', source: 'x',
        metadata: { reader: { kind: 'explain', claims: [{ text: 't', citations: [{ span: 's:1', material_title: canary }] }] } },
      },
      { cell_type: 'markdown', id: 'o', source: 'y', metadata: { reader: { kind: 'open', status: 'open', finding: { gate: 'G2', reason: canary } } } },
      {
        cell_type: 'code', id: 'l', source: 'z', execution_count: 1,
        metadata: { reader: { kind: 'lab' } },
        outputs: [
          { output_type: 'stream', name: 'stdout', text: canary },
          { output_type: 'error', ename: canary, evalue: canary, traceback: [canary] },
        ],
      },
    ];
    await view(nb as never);
    expect(document.querySelector('img')).toBeNull();
    expect(screen.getAllByText((t) => t.includes(canary)).length).toBeGreaterThanOrEqual(3);
  });
});

describe('diagnostic questions in a session (FR-NOTEBOOK-10, session revision)', () => {
  const diagnostic = {
    cells: [
      {
        cell_type: 'markdown',
        id: 'diag-1',
        source: 'Pretest',
        metadata: {
          reader: {
            kind: 'diagnostic',
            questions: [
              { id: 'd1', text: 'Which property holds?', concepts: ['quorum'], answer: { type: 'choice', options: ['Safety', 'Liveness'], correct: 0 } },
              { id: 'd2', text: 'Name one trade-off.' },
            ],
            routes: {},
          },
        },
      },
    ],
    metadata: {},
    nbformat: 4,
    nbformat_minor: 5,
  };

  it('a graded question shows its answer control in a session; a plain question stays text', async () => {
    const { LessonSessionContext } = await import('./session-context');
    const { LessonView } = await load(() => import('./LessonView'));
    const postEvent = vi.fn(async () => ({ status: 'inserted', outcome: 'correct' }));
    const session = { session_id: 's1', session_kind: 'lesson', lesson_id: 'l1', revision_sha256: 'a'.repeat(64), diagram_roles: null, rules_version: 2, registry_version: 1, served: [] };
    render(
      <LessonSessionContext.Provider value={{ session: session as never, postEvent: postEvent as never }}>
        <LessonView notebook={diagnostic as never} controller={fakeController() as never} loadEditor={() => new Promise<never>(() => undefined)} />
      </LessonSessionContext.Provider>,
    );
    expect(screen.getByRole('toolbar', { name: 'Which property holds?' })).toBeTruthy();
    expect(screen.getByText('Name one trade-off.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Liveness' }));
    await waitFor(() => expect(postEvent).toHaveBeenCalledWith(expect.objectContaining({ kind: 'answer', session_id: 's1', item_id: 'd1', response: 1 })));
  });

  it('outside a session the graded question is its text, with no control', async () => {
    await view(diagnostic as never);
    expect(screen.getByText('Which property holds?')).toBeTruthy();
    expect(screen.queryByRole('toolbar', { name: 'Which property holds?' })).toBeNull();
  });
});

describe('graph check items and diagram slots (FR-NOTEBOOK-14, FR-NOTEBOOK-17)', () => {
  const DIAGRAM = 'dia:synthetic-max';
  const diagrams = readJson<{ metadata: { reader: { diagrams: unknown[] } } }>('spec/fixtures/WEB-DIAGRAM/lesson.json').metadata.reader.diagrams;
  const SHA = 'a'.repeat(64);
  const graphCheck = {
    cells: [
      {
        cell_type: 'markdown',
        id: 'check-g',
        source: 'Check',
        metadata: { reader: { kind: 'check', items: [{ item_id: 'g1', text: 'Link them', answer: { type: 'graph', diagram: DIAGRAM, rel: 'causes' } }] } },
      },
    ],
    metadata: { reader: { diagrams } },
    nbformat: 4,
    nbformat_minor: 5,
  };

  it('a graph check item renders GraphAnswer; its submit posts the answer with the served serve_id and shows a wrong as incorrect', async () => {
    const { LessonSessionContext } = await import('./session-context');
    const { LessonView } = await load(() => import('./LessonView'));
    const postEvent = vi.fn(async () => ({ status: 'inserted', outcome: 'wrong' }));
    const served = [{ serve_id: 'v-g', lesson_id: 'l1', revision_sha256: SHA, cell_id: 'check-g', item_id: 'g1', served_as: 'recheck' }];
    const session = { session_id: 's2', session_kind: 'lesson', lesson_id: 'l1', revision_sha256: SHA, diagram_roles: null, rules_version: 2, registry_version: 1, served };
    render(
      <LessonSessionContext.Provider value={{ session: session as never, postEvent: postEvent as never }}>
        <LessonView notebook={graphCheck as never} controller={fakeController() as never} loadEditor={() => new Promise<never>(() => undefined)} />
      </LessonSessionContext.Provider>,
    );
    fireEvent.click(await screen.findByRole('button', { name: 'Submit' }));
    await waitFor(() =>
      expect(postEvent).toHaveBeenCalledWith(expect.objectContaining({ kind: 'answer', session_id: 's2', cell_id: 'check-g', item_id: 'g1', response: [], serve_id: 'v-g' })),
    );
    expect(await screen.findByText('Not quite. Compare with the reference.')).toBeTruthy();
  });

  it('an explain cell that names a diagram renders the diagram after its text, and its mermaid reader-diagram fence is not rendered twice', async () => {
    const { LessonView } = await load(() => import('./LessonView'));
    const explain = {
      cells: [
        {
          cell_type: 'markdown',
          id: 'explain-1',
          source: 'Intro sentence.\n\n```mermaid reader-diagram\ngraph TD\nA-->B\n```\n',
          metadata: { reader: { kind: 'explain', diagram: DIAGRAM, claims: [] } },
        },
      ],
      metadata: { reader: { diagrams } },
      nbformat: 4,
      nbformat_minor: 5,
    };
    const { container } = render(<LessonView notebook={explain as never} controller={fakeController() as never} loadEditor={() => new Promise<never>(() => undefined)} />);
    expect(screen.getByText('Intro sentence.')).toBeTruthy();
    expect(container.querySelector('[data-cell-id="explain-1"] .diagram')).not.toBeNull();
    expect(container.querySelector('[data-cell-id="explain-1"]')?.textContent ?? '').not.toContain('A-->B');
  });
});

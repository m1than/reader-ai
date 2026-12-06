// @trace INV-GOAL-8
// The web sends goal writes only on the learner's action: the request log over the panel's and the page's load,
// poll and keyboard walk; the bodies against the controls; and a source scan for storage, console and HTML sinks.
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { load } from '../app/testing/load';
import { repoRoot } from '../app/testing/fixtures';
import { body, goalFixture, goalServer } from './testkit';

type Panel = typeof import('./IntakePanel');
type ApiMod = typeof import('./api');

const fx = goalFixture();
const C = fx.ids.course;
const I = fx.ids.intake;

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const tabThrough = async (n = 30) => {
  for (let i = 0; i < n; i += 1) {
    await act(async () => {
      fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Tab' });
      const focusable = [...document.querySelectorAll<HTMLElement>('button, input, textarea, select, a[href]')];
      focusable[i % Math.max(focusable.length, 1)]?.focus();
    });
  }
};

describe('goal writes only on the learner’s action (INV-GOAL-8)', () => {
  it('the panel: load and a keyboard walk send nothing; a pending poll sends GETs only', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { IntakePanel } = await load<Panel>(() => import('./IntakePanel'));
    const { createGoalApi } = await load<ApiMod>(() => import('./api'));
    expect(IntakePanel).toBeTypeOf('function');
    const server = goalServer({
      overrides: {
        'POST /api/goal/intakes': { status: 201, body: { ...body('pending'), frame: 'f', consent_texts: fx.views.start!.consent_texts } },
        [`GET /api/goal/intakes/${I}`]: { status: 200, body: body('pending') },
      },
    });
    const api = createGoalApi({ fetch: server.fetch, onUnauthorized: vi.fn() });
    render(
      <QueryClientProvider client={new QueryClient()}>
        <IntakePanel api={api} goalKey={{ material_id: 'up-1', course_title: 't' }} language="en" />
      </QueryClientProvider>,
    );
    await tabThrough();
    expect(server.log).toEqual([]);
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Set your goal' }));
    });
    const writes = server.writes().length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    await tabThrough();
    expect(server.writes().length).toBe(writes);
    expect(server.log.filter((r) => r.method === 'GET').length).toBeGreaterThanOrEqual(4);
  });

  it('the page: load, re-read and a keyboard walk send GETs and the one re-ask POST only', async () => {
    const { AppRoot } = await load(() => import('../app/AppRoot'));
    const server = goalServer();
    await act(async () => {
      render(<AppRoot initialPath={`/courses/${C}/goal`} fetch={server.fetch} navigateAway={vi.fn()} />);
    });
    await screen.findByRole('switch', { name: 'Send my goal to the tutor' });
    await tabThrough();
    expect(server.writes()).toEqual([{ method: 'POST', path: '/api/goal/reasks', body: { course_id: C } }]);
  });

  it('sends a start with consent off, and chips and flags as the controls show them', async () => {
    const { IntakePanel } = await load<Panel>(() => import('./IntakePanel'));
    const { createGoalApi } = await load<ApiMod>(() => import('./api'));
    const server = goalServer({ overrides: { 'POST /api/goal/intakes': { status: 201, body: { ...body('summary'), frame: 'f', consent_texts: fx.views.start!.consent_texts } } } });
    const api = createGoalApi({ fetch: server.fetch, onUnauthorized: vi.fn() });
    render(
      <QueryClientProvider client={new QueryClient()}>
        <IntakePanel api={api} goalKey={{ material_id: 'up-1', course_title: 't' }} language="en" />
      </QueryClientProvider>,
    );
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Set your goal' }));
    });
    expect((server.writes()[0]!.body as { consent_intake: boolean }).consent_intake).toBe(false);
    fireEvent.change(await screen.findByRole('combobox', { name: 'Your level' }), { target: { value: 'practiced' } });
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Approve' }));
    });
    expect(server.writes().at(-1)!.body).toMatchObject({ goal_kind: 'apply_at_work', self_level: 'practiced', consent_tutor: false, consent_compile: false });
    expect(Object.keys(server.writes().at(-1)!.body as object)).not.toEqual(expect.arrayContaining(['focus_lessons']));
  });

  it('keeps goal text out of storage, the console and HTML sinks (source scan of web/src/goal)', () => {
    const dir = join(repoRoot, 'web/src/goal');
    const files = readdirSync(dir).filter((f) => /\.(ts|tsx)$/.test(f) && !/\.(test|stories)\.tsx?$/.test(f) && f !== 'testkit.ts');
    expect(files.length).toBeGreaterThanOrEqual(5);
    for (const f of files) {
      const src = readFileSync(join(dir, f), 'utf8');
      expect(src, f).not.toMatch(/\b(localStorage|sessionStorage)\b/);
      expect(src, f).not.toMatch(/\bconsole\./);
      expect(src, f).not.toMatch(/dangerouslySetInnerHTML|innerHTML/);
      expect(src, f).not.toMatch(/history\.(push|replace)State|location\.(hash|search)\s*=/);
    }
  });
});

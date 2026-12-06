// @trace FR-IMPORT-3 FR-IMPORT-6
// The goal panel on /import (WEB-IMPORT FR-IMPORT-3's goal paragraph; WEB-PLAN FR-IMPORT-6's attach): hosted by
// ImportPage after the upload sections, keyed by the upload's material, then given the course id after "Create the
// course". Fake upload and plan clients; the goal routes from VEC-GOAL-9 (web/src/goal/testkit.ts).
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { readFileSync } from 'node:fs';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ServicesContext } from '../app/context';
import { webRoot } from '../app/testing/fixtures';
import { load } from '../app/testing/load';
import { goalServer, refusal, type GoalServer, type Override } from '../goal/testkit';
import type { UploadApi, UploadView } from './api';
import type { PlanApi } from './plan/api';

const V = (JSON.parse(readFileSync(`${webRoot}../spec/fixtures/WEB-IMPORT/responses.json`, 'utf8')) as { views: Record<string, UploadView> }).views;
const COURSE = '5a1c0d2e-0000-4000-8000-000000000c01';
const I = '5a1c0d2e-0000-4000-8000-0000000000f1';

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const pdf = () => new File(['%PDF-1.7\n' + 'x'.repeat(64)], 'Synthetic chapter 1.pdf', { type: 'application/pdf' });

const uploadApi = (views: UploadView[]): UploadApi & { cancel: ReturnType<typeof vi.fn> } => {
  // Each upload answers the next view; the processing poll answers the view with that upload's id.
  let u = 0;
  return {
    upload: vi.fn(() => ({ done: Promise.resolve({ kind: 'upload' as const, view: views[Math.min(u++, views.length - 1)]! }), abort: vi.fn() })),
    view: vi.fn(async (id: string) => views.find((v) => v.id === id) ?? views[0]!),
    converter: vi.fn(async () => ({ state: 'online' as const, seen_at: null, converter_version: null, strays: 0, busy: 'none' as const, stale: false })),
    cancel: vi.fn(async () => undefined),
    discard: vi.fn(async () => undefined),
    retry: vi.fn(async () => ({ kind: 'restarted' as const })),
  };
};

const planApi = (materialId: string): PlanApi => ({
  materials: vi.fn(async () => ({ materials: [{ id: materialId, status: 'imported', page_count: 30 }] })),
  stored: vi.fn(async () => null),
  preview: vi.fn(async (b) => ({
    plan_sha256: 'a'.repeat(64),
    inputs: { ...b, start_date: '2026-01-01' },
    lessons: [],
    summary: {
      lesson_count: 2, fixed_count: 0, new_count: 2, study_days: 14, start_date: '2026-01-01', end: '2026-01-14', days_left: 14,
      spare_days: 0, minutes_mean: 9, minutes_max: 12, required_minutes: 18, finish_by: '2026-01-14', fits: true, reasons: [], suggest: null,
    },
    estimate: { course_low_usd: '1.20', course_high_usd: '2.80', first_lesson: null, run_cap_usd: '8.00', basis: 'L02', basis_kchars: '58.938', mean_lesson_kchars: null, extrapolated: false },
  })),
  confirm: vi.fn(async () => ({ course_id: COURSE, plan_course_id: 'plan-x', lessons: [], created: 2, removed: 0, replayed: false, compile: null })),
});

const mount = async (opts: { views?: UploadView[]; material?: string; overrides?: Record<string, Override> } = {}) => {
  const { ImportPage } = await load<typeof import('./ImportPage')>(() => import('./ImportPage'));
  expect(ImportPage).toBeTypeOf('function');
  const server: GoalServer = goalServer({ overrides: opts.overrides });
  const views = opts.views ?? [V.converting!];
  const upload = uploadApi(views);
  const plan = planApi(opts.material ?? views[0]!.material_id);
  const services = { api: {} as never, notify: vi.fn(), navigateAway: vi.fn(), plan, upload, http: { fetch: server.fetch, onUnauthorized: vi.fn() } };
  await act(async () => {
    render(
      <ServicesContext.Provider value={services}>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <ImportPage />
        </QueryClientProvider>
      </ServicesContext.Provider>,
    );
  });
  return { server, upload, plan };
};

const uploadFile = async () => {
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  await act(async () => {
    fireEvent.change(input, { target: { files: [pdf()] } });
  });
  await waitFor(() => expect((screen.getByRole('button', { name: 'Upload' }) as HTMLButtonElement).disabled).toBe(false));
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Upload' }));
  });
};
const goalSection = () => document.querySelector('section#goal');
const press = async (name: string) => {
  await act(async () => {
    fireEvent.click(await screen.findByRole('button', { name }));
  });
};
const createCourse = async () => {
  await waitFor(() => expect((screen.getByRole('button', { name: 'Plan study time' }) as HTMLButtonElement).disabled).toBe(false));
  await press('Plan study time');
  fireEvent.change(await screen.findByLabelText('Total weeks'), { target: { value: '2' } });
  await waitFor(() => expect((screen.getByRole('button', { name: 'Create the course' }) as HTMLButtonElement).disabled).toBe(false), { timeout: 2000 });
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Create the course' }));
  });
};

describe('the goal panel while processing (FR-IMPORT-3)', () => {
  it('appears once an upload view exists, keyed by its material, title and language; nothing sent before the press', async () => {
    const { server } = await mount();
    expect(goalSection()).toBeNull();
    await uploadFile();
    await waitFor(() => expect(goalSection()).not.toBeNull());
    const sections = [...document.querySelectorAll('section')];
    expect(sections.indexOf(goalSection() as HTMLElement)).toBeGreaterThan(sections.findIndex((s) => s.getAttribute('aria-labelledby') === 'processing-h'));
    expect(server.to('/api/goal')).toEqual([]);
    await press('Set your goal');
    expect(server.writes()[0]!.body).toEqual({ material_id: V.converting!.material_id, course_title: 'Synthetic chapter 1', language: 'en', consent_intake: false });
  });

  it('cleans the title (.PDF, a tab) and falls back to the material id; uses the interface language for “other”', async () => {
    const cases: Array<[Partial<UploadView>, string, string]> = [
      [{ filename: 'Book\tTwo.PDF' }, 'Book Two', 'en'],
      [{ filename: '.pdf' }, V.converting!.material_id, 'en'],
      [{ filename: 'Kniga.pdf', language: 'other' }, 'Kniga', 'en'],
      [{ filename: 'Kniga.pdf', language: 'ru' }, 'Kniga', 'ru'],
    ];
    for (const [over, title, language] of cases) {
      const { server } = await mount({ views: [{ ...V.converting!, ...over }] });
      await uploadFile();
      await press('Set your goal');
      expect(server.writes()[0]!.body).toMatchObject({ course_title: title, language });
      cleanup();
    }
  });

  it('goes after Cancel and on a failed view while unstarted', async () => {
    await mount({ views: [V.converting!] });
    await uploadFile();
    await waitFor(() => expect(goalSection()).not.toBeNull());
    await press('Cancel');
    await press('Cancel the upload');
    await waitFor(() => expect(goalSection()).toBeNull());
    cleanup();
    await mount({ views: [V.failed_reconvert!] });
    await uploadFile();
    await screen.findByRole('button', { name: 'Retry' });
    expect(goalSection()).toBeNull();
  });
});

describe('the goal after “Create the course” (FR-IMPORT-6)', () => {
  it('attaches the material to the new course; a started panel re-reads once and keeps a typed answer', async () => {
    // The testkit answers attach as the server does: a started intake is attached and its step bumped.
    const { server } = await mount();
    await uploadFile();
    await press('Set your goal');
    fireEvent.change(await screen.findByRole('textbox', { name: /what will you be able to do/ }), { target: { value: 'half typed' } });
    await createCourse();
    await waitFor(() => expect(server.writes().map((w) => w.path)).toContain('/api/goal/attach'));
    expect(server.writes().find((w) => w.path === '/api/goal/attach')!.body).toEqual({ material_id: V.converting!.material_id, course_id: COURSE });
    await waitFor(() => expect(server.log.at(-1)).toMatchObject({ method: 'GET', path: `/api/goal/intakes/${I}` }));
    expect(server.writes().filter((w) => w.path === '/api/goal/intakes')).toHaveLength(1);
    expect((screen.getByRole('textbox', { name: /what will you be able to do/ }) as HTMLTextAreaElement).value).toBe('half typed');
    expect(screen.getByRole('link', { name: 'Next: your goal for this course.' }).getAttribute('href')).toBe('#goal');
  });

  it('an unstarted panel reads Continue after attached: true and Set after attached: false', async () => {
    await mount({ overrides: { 'POST /api/goal/attach': { status: 200, body: { attached: true, intake_id: I } } } });
    await uploadFile();
    await createCourse();
    expect(await screen.findByRole('button', { name: 'Continue your goal' })).toBeTruthy();
    cleanup();
    await mount();
    await uploadFile();
    await createCourse();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Set your goal' })).toBeTruthy());
  });

  it('creates a panel with both keys when none exists (a source planned without an upload)', async () => {
    const { server } = await mount({ material: 'synthetic-plan' });
    await createCourse();
    await waitFor(() => expect(goalSection()).not.toBeNull());
    expect(server.writes().find((w) => w.path === '/api/goal/attach')!.body).toEqual({ material_id: 'synthetic-plan', course_id: COURSE });
    await press('Set your goal');
    expect(server.writes().filter((w) => w.path === '/api/goal/intakes').at(-1)!.body).toEqual({ course_id: COURSE, course_title: '', language: 'en', consent_intake: false });
  });

  it('shows Retry on a network attach failure and repeats the attach; shows the draft_exists line', async () => {
    let fail = true;
    const { server } = await mount({ overrides: { 'POST /api/goal/attach': () => (fail ? { status: 503, body: { error: 'unavailable' } } : { status: 200, body: { attached: false } }) } });
    await uploadFile();
    await createCourse();
    expect(await screen.findByText('Could not link your goal to the new course.')).toBeTruthy();
    fail = false;
    await press('Retry');
    expect(server.writes().filter((w) => w.path === '/api/goal/attach')).toHaveLength(2);
    cleanup();
    await mount({ overrides: { 'POST /api/goal/attach': refusal('draft_exists') } });
    await uploadFile();
    await createCourse();
    expect(await screen.findByText('This course already has an open goal interview; continue it on its goal page.')).toBeTruthy();
  });

  it('leaves a started panel of another material untouched and links the new course’s goal page', async () => {
    const { server } = await mount({ material: 'synthetic-plan' });
    await uploadFile();
    await press('Set your goal');
    await createCourse();
    await waitFor(() => expect(server.writes().map((w) => w.path)).toContain('/api/goal/attach'));
    expect(screen.getByRole('link', { name: 'Next: your goal for this course.' }).getAttribute('href')).toBe(`/courses/${COURSE}/goal`);
    expect(server.log.filter((r) => r.method === 'GET' && r.path.startsWith('/api/goal/intakes/'))).toHaveLength(0);
  });

  it('keeps a started panel when a second upload reports another material', async () => {
    await mount({ views: [V.converting!, { ...V.converting!, id: '22222222-2222-4222-8222-222222222222', material_id: 'up-other' }] });
    await uploadFile();
    await press('Set your goal');
    await screen.findByRole('textbox');
    await uploadFile();
    expect(screen.getByRole('textbox')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Set your goal' })).toBeNull();
  });
});

// @trace FR-IMPORT-5
// The deadline-against-pace lever on an unfit re-plan (WEB-PLAN FR-IMPORT-5's goal paragraph; SRV-GOAL FR-GOAL-31's
// NotNeededLever): the line and link with two "not needed" lessons, nothing otherwise, no goal read on a fresh plan.
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ServicesContext } from '../../app/context';
import { load } from '../../app/testing/load';
import { body, goalFixture, goalServer, type Override } from '../../goal/testkit';
import type { PlanApi, Preview, StoredPlan } from './api';

const fx = goalFixture();
const C = fx.ids.course;
const L = fx.ids.lessons;

afterEach(cleanup);

const preview = (fits: boolean): Preview => ({
  plan_sha256: 'a'.repeat(64),
  inputs: { material_id: 'synthetic', total_weeks: 2, minutes_per_day: 60, rate: '2.64', start_date: '2026-01-01', today: '2026-01-01' },
  lessons: [],
  summary: {
    lesson_count: 14, fixed_count: 0, new_count: 14, study_days: 14, start_date: '2026-01-01', end: '2026-01-14', days_left: 14, spare_days: 0,
    minutes_mean: 70, minutes_max: 70, required_minutes: 980, finish_by: fits ? '2026-01-14' : null, fits,
    reasons: fits ? [] : ['minutes'], suggest: fits ? null : { minutes_per_day: 70, total_weeks: 3 },
  },
  estimate: { course_low_usd: '1.20', course_high_usd: '2.80', first_lesson: null, run_cap_usd: '8.00', basis: 'L02', basis_kchars: '58.938', mean_lesson_kchars: null, extrapolated: false },
});
const stored: StoredPlan = {
  course_id: C,
  plan_course_id: 'plan-x',
  inputs: { material_id: 'synthetic', total_weeks: 2, minutes_per_day: 60, rate: '2.64', start_date: '2026-01-01' },
  plan_sha256: 'a'.repeat(64),
  started: 1,
};
const api = (fits: boolean): PlanApi => ({
  materials: vi.fn(async () => ({ materials: [] })),
  stored: vi.fn(async () => stored),
  preview: vi.fn(async () => preview(fits)),
  confirm: vi.fn(),
});
const twoNotNeeded: Record<string, Override> = {
  [`GET /api/goal?course_id=${C}&language=en`]: { status: 200, body: { ...body('page.with_goal'), current: { ...(body('page.with_goal').current as object), skip_lessons: [L[1], L[2]] } } },
};

const mount = async (fits: boolean, plan: StoredPlan | null, overrides: Record<string, Override> = {}) => {
  const { PlanSection } = await load(() => import('./PlanSection'));
  const server = goalServer({ overrides });
  const services = { api: {} as never, notify: vi.fn(), navigateAway: vi.fn(), http: { fetch: server.fetch, onUnauthorized: vi.fn() } };
  await act(async () => {
    render(
      <ServicesContext.Provider value={services}>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <PlanSection api={api(fits)} materialId="synthetic" stored={plan} locale="en-GB" today={() => '2026-01-01'} />
        </QueryClientProvider>
      </ServicesContext.Provider>,
    );
  });
  if (!plan) fireEvent.change(screen.getByLabelText('Total weeks'), { target: { value: '2' } });
  await waitFor(() => expect(screen.getByRole('status').textContent).toMatch(/^Estimate updated/), { timeout: 2000 });
  await new Promise((r) => setTimeout(r, 20));
  return server;
};
const LINE = '2 lessons are marked “not needed” in your goal. Deleting the ones you have not started shortens the plan.';

describe('the “not needed” lever (FR-IMPORT-5, ADR-0046 D7)', () => {
  it('adds the line and the goal link to an unfit re-plan’s callout', async () => {
    await mount(false, stored, twoNotNeeded);
    const line = await screen.findByText(LINE);
    expect(line.closest('.plan-notice')).not.toBeNull();
    expect(screen.getByRole('link', { name: 'Open your goal' }).getAttribute('href')).toBe(`/courses/${C}/goal`);
  });

  it('adds nothing when it fits, with none marked, or on a 404', async () => {
    await mount(true, stored, twoNotNeeded);
    expect(screen.queryByText(LINE)).toBeNull();
    cleanup();
    await mount(false, stored, {
      [`GET /api/goal?course_id=${C}&language=en`]: { status: 200, body: { ...body('page.with_goal'), current: { ...(body('page.with_goal').current as object), skip_lessons: [] } } },
    });
    expect(screen.queryByText(/marked “not needed”/)).toBeNull();
    cleanup();
    await mount(false, { ...stored, course_id: 'c-missing' });
    expect(screen.queryByText(/marked “not needed”/)).toBeNull();
  });

  it('reads no goal on a fresh plan', async () => {
    const server = await mount(false, null, twoNotNeeded);
    expect(screen.queryByText(LINE)).toBeNull();
    expect(server.to('/api/goal')).toEqual([]);
  });
});

// @trace FR-MANAGE-3 FR-MANAGE-4
// WEB-MANAGE's goal items (ADR-0046 Rework row 3): the course menu's Goal link, SRV-GOAL's "not needed" lever in
// "Change dates and pace", and SRV-GOAL's lesson flags on the rows of `/`. Fake API from VEC-MANAGE-1 with the goal
// route answered from VEC-GOAL-9's page body.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { load } from '../app/testing/load';
import { body } from '../goal/testkit';
import { fakeServer, fixture, type FakeServer, type Override } from './testkit';

afterEach(cleanup);

const mount = async (server: FakeServer) => {
  const { AppRoot } = await load(() => import('../app/AppRoot'));
  await act(async () => {
    render(<AppRoot initialPath="/lessons" fetch={server.fetch} navigateAway={vi.fn()} />);
  });
};
const openMenu = async (name: string) => {
  fireEvent.click(await screen.findByRole('button', { name: `Actions for ${name}` }));
  return screen.findByRole('menu');
};
const goalOf = (focus: string[], skip: string[]): Override => ({
  status: 200,
  body: { ...body('page.with_goal'), course_id: 'c-fixture', current: { ...(body('page.with_goal').current as object), focus_lessons: focus, skip_lessons: skip } },
});
const row = (title: string) => [...document.querySelectorAll('section.course-group li')].find((li) => li.textContent?.includes(title)) as HTMLElement;
const goalReads = (server: FakeServer) => server.log.filter((r) => r.method === 'GET' && r.path.startsWith('/api/goal?'));

describe('the course menu’s Goal link (FR-MANAGE-3)', () => {
  it('links each active course to its goal page, right after the dates item', async () => {
    const server = fakeServer();
    await mount(server);
    let menu = await openMenu('Fixture course');
    const labels = within(menu).getAllByRole('menuitem').map((i) => i.textContent);
    expect(labels.indexOf('Goal')).toBe(labels.indexOf('Change dates and pace…') + 1);
    expect(within(menu).getByRole('menuitem', { name: 'Goal' }).getAttribute('href')).toBe('/courses/c-fixture/goal');
    fireEvent.keyDown(menu, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('menu')).toBeNull());
    menu = await openMenu('Another course');
    expect(within(menu).getByRole('menuitem', { name: 'Goal' }).getAttribute('href')).toBe('/courses/c-other/goal');
  });

  it('places the lever under an unfit preview in Change dates and pace, and nothing when it fits', async () => {
    const fx = fixture();
    const unfit = { ...(fx.plan_preview as object), summary: { ...((fx.plan_preview as { summary: object }).summary), fits: false, reasons: ['minutes'], suggest: null } };
    let server = fakeServer({
      overrides: {
        'POST /api/plans/preview': { status: 200, body: unfit },
        'GET /api/goal?course_id=c-fixture&language=en': goalOf([], ['w02', 'w04']),
      },
    });
    await mount(server);
    fireEvent.click(within(await openMenu('Fixture course')).getByRole('menuitem', { name: 'Change dates and pace…' }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.change(await within(dialog).findByRole('spinbutton', { name: 'Total weeks' }), { target: { value: '6' } });
    expect(await within(dialog).findByText('2 lessons are marked “not needed” in your goal. Deleting the ones you have not started shortens the plan.')).toBeTruthy();
    expect(within(dialog).getByRole('link', { name: 'Open your goal' }).getAttribute('href')).toBe('/courses/c-fixture/goal');
    cleanup();
    server = fakeServer({ overrides: { 'GET /api/goal?course_id=c-fixture&language=en': goalOf([], ['w02', 'w04']) } });
    await mount(server);
    fireEvent.click(within(await openMenu('Fixture course')).getByRole('menuitem', { name: 'Change dates and pace…' }));
    const fits = await screen.findByRole('dialog');
    fireEvent.change(await within(fits).findByRole('spinbutton', { name: 'Total weeks' }), { target: { value: '6' } });
    await waitFor(() => expect(server.to('/api/plans/preview').length).toBeGreaterThan(0));
    await new Promise((r) => setTimeout(r, 50));
    expect(within(fits).queryByText(/marked “not needed”/)).toBeNull();
  });
});

describe('goal flags on the lesson rows (FR-MANAGE-4)', () => {
  it('flags a focus and a “not needed” lesson, reading each course’s goal once', async () => {
    const server = fakeServer({ overrides: { 'GET /api/goal?course_id=c-fixture&language=en': goalOf(['w01'], ['w04']) } });
    await mount(server);
    await waitFor(() => expect(within(row('Fixture lesson W01')).getByText('Focus')).toBeTruthy());
    expect(within(row('Распределённый консенсус')).getByText('Not needed')).toBeTruthy();
    expect(within(row('Fixture lesson W02')).queryByText(/^(Focus|Not needed)$/)).toBeNull();
    expect(within(row('Another course, lesson 1')).queryByText(/^(Focus|Not needed)$/)).toBeNull();
    const paths = goalReads(server).map((r) => r.path);
    expect(paths.filter((p) => p.includes('course_id=c-fixture'))).toHaveLength(1);
    expect(paths.filter((p) => p.includes('course_id=c-other'))).toHaveLength(1);
  });

  it('renders no flag and reads no goal for a learner', async () => {
    const server = fakeServer({ role: 'learner', overrides: { 'GET /api/goal?course_id=c-fixture&language=en': goalOf(['w01'], ['w04']) } });
    await mount(server);
    await screen.findAllByText('Fixture lesson W01: one cell of every kind');
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText('Focus')).toBeNull();
    expect(goalReads(server)).toEqual([]);
  });
});

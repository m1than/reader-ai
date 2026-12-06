// @trace FR-GOAL-31
// Lesson flags and the "not needed" lever: one goal read per course, the chips, the lever's text and link, and the
// shared query key that a goal write invalidates.
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { ServicesContext, type Services } from '../app/context';
import { load } from '../app/testing/load';
import { body, goalFixture, goalServer, servicesFor, type GoalServer, type Override } from './testkit';

type Flags = typeof import('./flags');
type PageMod = typeof import('./GoalPage');

const fx = goalFixture();
const C = fx.ids.course;
const L = fx.ids.lessons;
const OTHER = fx.ids.course_no_goal;

afterEach(cleanup);

const wrap = async (ui: ReactNode, overrides: Record<string, Override> = {}) => {
  const server = goalServer({ overrides });
  const services = (await servicesFor(server)) as unknown as Services;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await act(async () => {
    render(
      <ServicesContext.Provider value={services}>
        <QueryClientProvider client={client}>{ui}</QueryClientProvider>
      </ServicesContext.Provider>,
    );
  });
  return server;
};
const goalReads = (server: GoalServer, course: string) => server.log.filter((r) => r.method === 'GET' && r.path.startsWith(`/api/goal?course_id=${course}&`));

describe('lesson flags (FR-GOAL-31)', () => {
  it('reads each course’s goal once and flags focus and “not needed” lessons only', async () => {
    const { LessonFlag } = await load<Flags>(() => import('./flags'));
    expect(LessonFlag).toBeTypeOf('function');
    const server = await wrap(
      <ul>
        {L.map((id) => (
          <li key={id} data-testid={id}>
            <LessonFlag courseId={C} lessonId={id} />
          </li>
        ))}
        <li data-testid="other">
          <LessonFlag courseId={OTHER} lessonId={L[0]!} />
        </li>
      </ul>,
    );
    await waitFor(() => expect(screen.getByTestId(L[0]!).textContent).toBe('Focus'));
    expect(screen.getByTestId(L[1]!).textContent).toBe('');
    expect(screen.getByTestId(L[2]!).textContent).toBe('Not needed');
    expect(screen.getByTestId('other').textContent).toBe('');
    expect(goalReads(server, C)).toHaveLength(1);
    expect(goalReads(server, OTHER)).toHaveLength(1);
  });

  it('shows no chip on a 404', async () => {
    const { LessonFlag } = await load<Flags>(() => import('./flags'));
    await wrap(<span data-testid="x"><LessonFlag courseId="c-missing" lessonId={L[0]!} /></span>);
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.getByTestId('x').textContent).toBe('');
  });

  it('re-reads after a goal write on the goal page (the shared key is invalidated)', async () => {
    const { LessonFlag } = await load<Flags>(() => import('./flags'));
    const { GoalPage } = await load<PageMod>(() => import('./GoalPage'));
    expect(GoalPage).toBeTypeOf('function');
    const server = await wrap(
      <>
        <LessonFlag courseId={C} lessonId={L[0]!} />
        <GoalPage courseId={C} />
      </>,
    );
    const toggle = await screen.findByRole('switch', { name: 'Send my goal to the tutor' });
    const before = goalReads(server, C).length;
    expect(before).toBe(1);
    await act(async () => {
      fireEvent.click(toggle);
    });
    await waitFor(() => expect(goalReads(server, C).length).toBe(before + 1));
  });
});

describe('the “not needed” lever (FR-GOAL-31)', () => {
  it('names the count and links the goal page when the plan does not fit', async () => {
    const { NotNeededLever } = await load<Flags>(() => import('./flags'));
    expect(NotNeededLever).toBeTypeOf('function');
    const two = { ...(body('page.with_goal').current as object), skip_lessons: [L[1], L[2]] };
    await wrap(<NotNeededLever courseId={C} fits={false} />, { [`GET /api/goal?course_id=${C}&language=en`]: { status: 200, body: { ...body('page.with_goal'), current: two } } });
    expect(await screen.findByText('2 lessons are marked “not needed” in your goal. Deleting the ones you have not started shortens the plan.')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Open your goal' }).getAttribute('href')).toBe(`/courses/${C}/goal`);
  });

  it('renders nothing when it fits, with none marked, or on a 404', async () => {
    const { NotNeededLever } = await load<Flags>(() => import('./flags'));
    const cases: Array<[ReactNode, Record<string, Override>]> = [
      [<NotNeededLever key="a" courseId={C} fits />, {}],
      [<NotNeededLever key="b" courseId={C} fits={false} />, { [`GET /api/goal?course_id=${C}&language=en`]: { status: 200, body: { ...body('page.with_goal'), current: { ...(body('page.with_goal').current as object), skip_lessons: [] } } } }],
      [<NotNeededLever key="c" courseId="c-missing" fits={false} />, {}],
    ];
    for (const [ui, overrides] of cases) {
      await wrap(<div data-testid="lever">{ui}</div>, overrides);
      await new Promise((r) => setTimeout(r, 20));
      expect(screen.getByTestId('lever').textContent).toBe('');
      cleanup();
    }
  });
});

// SRV-GOAL FR-GOAL-27 [story]: the goal page with a goal and the re-ask card, and without a goal, light and dark, from
// VEC-GOAL-9's synthetic bodies.
import type { Decorator, Meta, StoryObj } from '@storybook/react-vite';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import bodies from '../../../spec/fixtures/SRV-GOAL/web-bodies.json';
import { createApi } from '../app/api';
import { ServicesContext } from '../app/context';
import { sampleMe, themed, withRouter } from '../ui/story';
import { GoalPage } from './GoalPage';

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

const goalServices =
  (withGoal: boolean): Decorator =>
  (Story) => {
    const fetchFn: typeof fetch = async (input) => {
      const url = String(input);
      if (url === '/api/me') return json(sampleMe);
      if (url === '/api/lessons') return json({ lessons: [] });
      if (url.startsWith('/api/goal?')) return json(withGoal ? bodies.page.with_goal : bodies.page.without_goal);
      if (url === '/api/goal/reasks') return json(withGoal ? bodies.reask.open : bodies.reask.none);
      return json({ error: 'not_found' }, 404);
    };
    const deps = { fetch: fetchFn, onUnauthorized: () => undefined };
    return (
      <ServicesContext.Provider value={{ api: createApi(deps), http: deps, notify: () => undefined, navigateAway: () => undefined }}>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <Story />
        </QueryClientProvider>
      </ServicesContext.Provider>
    );
  };

const meta = { title: 'Goal/Goal page', component: GoalPage, args: { courseId: bodies.ids.course } } satisfies Meta<typeof GoalPage>;
export default meta;

type Story = StoryObj<typeof meta>;
export const WithGoalLight: Story = { decorators: [withRouter, goalServices(true), themed('light')] };
export const WithGoalDark: Story = { decorators: [withRouter, goalServices(true), themed('dark')] };
export const WithoutGoalLight: Story = { args: { courseId: bodies.ids.course_no_goal }, decorators: [withRouter, goalServices(false), themed('light')] };
export const WithoutGoalDark: Story = { args: { courseId: bodies.ids.course_no_goal }, decorators: [withRouter, goalServices(false), themed('dark')] };

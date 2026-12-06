// SRV-GOAL FR-GOAL-26 [story]: the intake panel in ask (Q2 with chips), pending, Q6 and summary, light and dark, from
// VEC-GOAL-9's synthetic bodies (no real person, no book text).
import type { Meta, StoryObj } from '@storybook/react-vite';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import bodies from '../../../spec/fixtures/SRV-GOAL/web-bodies.json';
import { themed } from '../ui/story';
import { createGoalApi, type StartView } from './api';
import { IntakePanel } from './IntakePanel';

type Name = 'q2_ask' | 'pending' | 'q6_ask' | 'summary';
const views = bodies.views as unknown as Record<string, Omit<StartView, 'frame' | 'consent_texts'>>;
const startOf = (name: Name): StartView => ({ ...views[name]!, frame: bodies.views.start.frame, consent_texts: bodies.views.start.consent_texts });
const answer = (name: Name): typeof fetch => async () => new Response(JSON.stringify(views[name]), { status: 200, headers: { 'Content-Type': 'application/json' } });

function Panel({ name }: { name: Name }) {
  const api = createGoalApi({ fetch: answer(name), onUnauthorized: () => undefined });
  return (
    <QueryClientProvider client={new QueryClient()}>
      <div className="page">
        <IntakePanel api={api} goalKey={{ course_id: bodies.ids.course }} language="en" initial={startOf(name)} />
      </div>
    </QueryClientProvider>
  );
}

const meta = { title: 'Goal/Intake panel', component: Panel } satisfies Meta<typeof Panel>;
export default meta;

type Story = StoryObj<typeof meta>;
export const AskLight: Story = { args: { name: 'q2_ask' }, decorators: [themed('light')] };
export const AskDark: Story = { args: { name: 'q2_ask' }, decorators: [themed('dark')] };
export const PendingLight: Story = { args: { name: 'pending' }, decorators: [themed('light')] };
export const PendingDark: Story = { args: { name: 'pending' }, decorators: [themed('dark')] };
export const LessonsLight: Story = { args: { name: 'q6_ask' }, decorators: [themed('light')] };
export const LessonsDark: Story = { args: { name: 'q6_ask' }, decorators: [themed('dark')] };
export const SummaryLight: Story = { args: { name: 'summary' }, decorators: [themed('light')] };
export const SummaryDark: Story = { args: { name: 'summary' }, decorators: [themed('dark')] };

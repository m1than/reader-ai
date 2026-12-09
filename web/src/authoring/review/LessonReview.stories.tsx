// WEB-AUTHORING FR-AUTHORING-7..9, -12: the G2 screen in each state of VEC-AUTHORING-1, Light and Dark, with loading,
// error and empty (no run's report) states.
import type { Decorator, Meta, StoryObj } from '@storybook/react-vite';
import { themed, withoutEventSource } from '../../ui/story';
import { apiError, fakePort, run } from '../testkit';
import { LessonReview } from './LessonReview';

const withPort =
  (port: ReturnType<typeof fakePort>): Decorator =>
  () => <LessonReview runId="run-1" port={port} />;

const meta = { title: 'Authoring/LessonReview', component: LessonReview, args: { runId: 'run-1', port: fakePort() }, beforeEach: withoutEventSource } satisfies Meta<typeof LessonReview>;
export default meta;

type Story = StoryObj<typeof meta>;
const withRun = (body: Parameters<typeof run>[0]) => fakePort({ run: async () => run(body) });
const report = { publishable: true, failing: [], blocking_open: 0 };

export const WaitingLight: Story = { decorators: [withPort(withRun({ g2_state: 'waiting', g2: report })), themed('light')] };
export const WaitingDark: Story = { decorators: [withPort(withRun({ g2_state: 'waiting', g2: report })), themed('dark')] };
export const NotPublishable: Story = {
  decorators: [
    withPort(withRun({ g2_state: 'not_publishable', g2: { publishable: false, failing: ['claims.blocking'], blocking_open: 2 } })),
    themed('light'),
  ],
};
export const Stale: Story = {
  decorators: [withPort(fakePort({ run: async () => run({ g2_state: 'stale' }), latestCompile: async () => run({ run_id: 'run-2', g2_state: null, state: 'running' }) })), themed('light')],
};
export const Published: Story = { decorators: [withPort(withRun({ g2_state: 'published', g2: report })), themed('light')] };
export const BudgetStopped: Story = {
  decorators: [
    withPort(withRun({ state: 'budget_exhausted', refusals: ['budget_exhausted'], g2_state: 'not_publishable', g2: { publishable: false, failing: [], blocking_open: 0 } })),
    themed('light'),
  ],
};
export const Running: Story = {
  decorators: [withPort(withRun({ state: 'running', g2_state: null, steps: [{ step: 1, stage: 'fact_check', status: 'running' }] })), themed('light')],
};
export const Cancelled: Story = { decorators: [withPort(withRun({ state: 'cancelled', g2_state: null })), themed('light')] };
export const Loading: Story = { decorators: [withPort(fakePort({ run: () => new Promise(() => undefined) })), themed('light')] };
export const ReadError: Story = {
  decorators: [
    withPort(
      fakePort({
        run: async () => {
          throw apiError(500, 'internal');
        },
      }),
    ),
    themed('light'),
  ],
};
export const NoReport: Story = { decorators: [withPort(withRun({ g2_state: null, g2: null })), themed('light')] };
// An empty run: no step yet, so only its status line shows (FR-AUTHORING-12).
export const EmptyRun: Story = {
  decorators: [withPort(withRun({ state: 'running', steps: [], g2_state: null, g2: null })), themed('light')],
};
// The Dark twin of each state above (FR-AUTHORING-14: every state Light and Dark).
export const EmptyRunDark: Story = {
  decorators: [withPort(withRun({ state: 'running', steps: [], g2_state: null, g2: null })), themed('dark')],
};
export const NotPublishableDark: Story = {
  decorators: [
    withPort(withRun({ g2_state: 'not_publishable', g2: { publishable: false, failing: ['claims.blocking'], blocking_open: 2 } })),
    themed('dark'),
  ],
};
export const StaleDark: Story = {
  decorators: [withPort(fakePort({ run: async () => run({ g2_state: 'stale' }), latestCompile: async () => run({ run_id: 'run-2', g2_state: null, state: 'running' }) })), themed('dark')],
};
export const PublishedDark: Story = { decorators: [withPort(withRun({ g2_state: 'published', g2: report })), themed('dark')] };
export const BudgetStoppedDark: Story = {
  decorators: [
    withPort(withRun({ state: 'budget_exhausted', refusals: ['budget_exhausted'], g2_state: 'not_publishable', g2: { publishable: false, failing: [], blocking_open: 0 } })),
    themed('dark'),
  ],
};
export const RunningDark: Story = {
  decorators: [withPort(withRun({ state: 'running', g2_state: null, steps: [{ step: 1, stage: 'fact_check', status: 'running' }] })), themed('dark')],
};
export const CancelledDark: Story = { decorators: [withPort(withRun({ state: 'cancelled', g2_state: null })), themed('dark')] };
export const LoadingDark: Story = { decorators: [withPort(fakePort({ run: () => new Promise(() => undefined) })), themed('dark')] };
export const ReadErrorDark: Story = {
  decorators: [
    withPort(
      fakePort({
        run: async () => {
          throw apiError(500, 'internal');
        },
      }),
    ),
    themed('dark'),
  ],
};
export const NoReportDark: Story = { decorators: [withPort(withRun({ g2_state: null, g2: null })), themed('dark')] };

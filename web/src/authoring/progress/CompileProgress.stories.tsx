// WEB-AUTHORING FR-AUTHORING-9: the run progress line in running, stalled, stage_failed, budget_exhausted and cancelled.
import type { Decorator, Meta, StoryObj } from '@storybook/react-vite';
import { themed, withoutEventSource } from '../../ui/story';
import { fakePort, run } from '../testkit';
import { CompileProgress } from './CompileProgress';

const withRun =
  (body: Parameters<typeof run>[0]): Decorator =>
  () => <CompileProgress runId="run-1" port={fakePort({ run: async () => run(body) })} />;

const meta = { title: 'Authoring/CompileProgress', component: CompileProgress, args: { runId: 'run-1', port: fakePort() }, beforeEach: withoutEventSource } satisfies Meta<typeof CompileProgress>;
export default meta;

type Story = StoryObj<typeof meta>;
const drafting = [{ step: 1, stage: 'fact_check', status: 'running' }];

export const RunningLight: Story = { decorators: [withRun({ state: 'running', steps: drafting, g2_state: null }), themed('light')] };
export const RunningDark: Story = { decorators: [withRun({ state: 'running', steps: drafting, g2_state: null }), themed('dark')] };
export const Stalled: Story = { decorators: [withRun({ state: 'stalled', steps: drafting, g2_state: null }), themed('light')] };
export const StageFailed: Story = {
  decorators: [withRun({ state: 'stage_failed', steps: [{ step: 1, stage: 'fact_check', status: 'dead' }], error: 'provider_missing', g2_state: null }), themed('light')],
};
export const BudgetExhausted: Story = {
  decorators: [withRun({ state: 'budget_exhausted', refusals: ['budget_exhausted'], g2_state: 'not_publishable', g2: { publishable: false, failing: [], blocking_open: 0 } }), themed('light')],
};
export const Cancelled: Story = { decorators: [withRun({ state: 'cancelled', g2_state: null }), themed('light')] };
// The Dark twins of the states above (FR-AUTHORING-14: every state Light and Dark).
export const StalledDark: Story = { decorators: [withRun({ state: 'stalled', steps: drafting, g2_state: null }), themed('dark')] };
export const StageFailedDark: Story = {
  decorators: [withRun({ state: 'stage_failed', steps: [{ step: 1, stage: 'fact_check', status: 'dead' }], error: 'provider_missing', g2_state: null }), themed('dark')],
};
export const BudgetExhaustedDark: Story = {
  decorators: [withRun({ state: 'budget_exhausted', refusals: ['budget_exhausted'], g2_state: 'not_publishable', g2: { publishable: false, failing: [], blocking_open: 0 } }), themed('dark')],
};
export const CancelledDark: Story = { decorators: [withRun({ state: 'cancelled', g2_state: null }), themed('dark')] };

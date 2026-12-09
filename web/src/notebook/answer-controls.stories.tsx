import type { Meta, StoryObj } from '@storybook/react-vite';
import { themed } from '../ui/story';
import { AnswerItem } from './answer-controls';

// WEB-NOTEBOOK FR-NOTEBOOK-14: the answer control by type, idle (before any attempt, so no key shows).
const postEvent = async () => ({ status: 'inserted', outcome: 'correct' });
const choice = {
  item_id: 'q2',
  type: 'choice',
  text: 'Which property does a quorum intersection give?',
  options: ['Safety', 'Liveness', 'Throughput'],
  correct: 0,
};

const meta = {
  title: 'Notebook/AnswerControls',
  component: AnswerItem,
  args: { revision: 'a'.repeat(64), cellId: 'check-a1', serveId: 'v2', session: { session_id: 's1' }, item: choice, postEvent },
} satisfies Meta<typeof AnswerItem>;
export default meta;

type Story = StoryObj<typeof meta>;
export const Light: Story = { decorators: [themed('light')] };
export const Dark: Story = { decorators: [themed('dark')] };
export const NumberField: Story = {
  args: { item: { item_id: 'q1', type: 'number', text: 'How many nodes form a majority of five?' } },
  decorators: [themed('light')],
};
export const ExactField: Story = {
  args: { item: { item_id: 'q3', type: 'exact', text: 'Name the protocol with leader election by terms.' } },
  decorators: [themed('light')],
};
export const SelfCheck: Story = {
  args: { item: { item_id: 'q4', type: 'self', text: 'Explain why two quorums of five always share a node.', key: 'Two sets of three among five must overlap.' } },
  decorators: [themed('light')],
};
export const OutsideSession: Story = { args: { session: null }, decorators: [themed('light')] };

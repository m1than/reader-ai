import type { Meta, StoryObj } from '@storybook/react-vite';
import { themed } from '../ui/story';
import { RecallCard } from './RecallCard';

// WEB-NOTEBOOK FR-NOTEBOOK-15: a recall card in a session (the disclosure, then the four ratings).
const card = { cell_id: 'recall-a1', kind: 'recall', front: 'What is a term in Raft?', back: 'A numbered period with at most one leader.' };
const meta = {
  title: 'Notebook/RecallCard',
  component: RecallCard,
  args: { card, session: { session_id: 's1' }, postEvent: async () => ({ status: 'inserted' }) },
} satisfies Meta<typeof RecallCard>;
export default meta;

type Story = StoryObj<typeof meta>;
export const Light: Story = { decorators: [themed('light')] };
export const Dark: Story = { decorators: [themed('dark')] };
/** Outside a session: the card shows, and no rating control appears. */
export const OutsideSession: Story = { args: { session: null }, decorators: [themed('light')] };

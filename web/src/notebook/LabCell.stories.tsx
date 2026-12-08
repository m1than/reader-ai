import type { Meta, StoryObj } from '@storybook/react-vite';
import { themed } from '../ui/story';
import { LabCell } from './LabCell';

// WEB-NOTEBOOK FR-NOTEBOOK-16: a lab cell's Run in a lesson session (posts lab_run beside the execute request).
const cell = { cell_id: 'lab-a1', kind: 'lab', source: 'print(1)' };
const meta = {
  title: 'Notebook/LabCell',
  component: LabCell,
  args: { cell, session: { session_id: 's1' }, postEvent: async () => ({ status: 'inserted' }), execute: () => undefined },
} satisfies Meta<typeof LabCell>;
export default meta;

type Story = StoryObj<typeof meta>;
export const Light: Story = { decorators: [themed('light')] };
export const Dark: Story = { decorators: [themed('dark')] };
/** Outside a session: Run executes and posts nothing. */
export const OutsideSession: Story = { args: { session: null }, decorators: [themed('light')] };

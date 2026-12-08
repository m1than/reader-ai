import type { Meta, StoryObj } from '@storybook/react-vite';
import { themed } from '../ui/story';
import { DiagramSlot } from './diagram-slot';

// WEB-NOTEBOOK FR-NOTEBOOK-17: the slot after an explain cell; its role from the open body (worked by default).
const cell = { kind: 'explain', metadata: { reader: { diagram: { id: 'dia:fork' } } } };
const meta = {
  title: 'Notebook/DiagramSlot',
  component: DiagramSlot,
  args: { cell, roles: { 'dia:fork': 'completion' }, sessionId: 's1', post: () => undefined },
} satisfies Meta<typeof DiagramSlot>;
export default meta;

type Story = StoryObj<typeof meta>;
export const Light: Story = { decorators: [themed('light')] };
export const Dark: Story = { decorators: [themed('dark')] };
/** A review session: every diagram renders as worked. */
export const ReviewSession: Story = { args: { sessionId: null }, decorators: [themed('light')] };

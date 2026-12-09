import type { Meta, StoryObj } from '@storybook/react-vite';
import lesson from '../../../spec/fixtures/WEB-DIAGRAM/lesson.json';
import { themed } from '../ui/story';
import { DiagramSlot } from './diagram-slot';

// WEB-NOTEBOOK FR-NOTEBOOK-17: the slot after an explain cell; its role from the open body (worked by default).
const specs = lesson.metadata.reader.diagrams;
const cell = { kind: 'explain', diagram: 'dia:synthetic-max' };
const meta = {
  title: 'Notebook/DiagramSlot',
  component: DiagramSlot,
  args: { cellId: 'explain-1', cell, specs, lang: 'en', roles: { 'dia:synthetic-max': 'completion' }, sessionId: 's1', post: async () => ({ status: 'inserted' }) },
} satisfies Meta<typeof DiagramSlot>;
export default meta;

type Story = StoryObj<typeof meta>;
export const Light: Story = { decorators: [themed('light')] };
export const Dark: Story = { decorators: [themed('dark')] };
/** A review session: every diagram renders as worked. */
export const ReviewSession: Story = { args: { sessionId: null }, decorators: [themed('light')] };

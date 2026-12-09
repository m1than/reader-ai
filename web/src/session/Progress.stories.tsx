import type { Meta, StoryObj } from '@storybook/react-vite';
import { themed } from '../ui/story';
import { Tracker } from './Progress';

// WEB-SESSION FR-SESSION-13: the habit tracker, for a fresh learner (no day yet), a learner with a missed day, and a
// long run (a studied day after each other).
const meta = {
  title: 'Session/Progress',
  component: Tracker,
  args: { days: [] },
} satisfies Meta<typeof Tracker>;
export default meta;

type Story = StoryObj<typeof meta>;
export const Light: Story = { decorators: [themed('light')] };
export const Dark: Story = { decorators: [themed('dark')] };
/** A fresh learner: no day yet. */
export const Fresh: Story = { args: { days: [] }, decorators: [themed('light')] };
/** A learner with a missed day: marked in text as well as colour. */
export const MissedDay: Story = {
  args: {
    days: [
      { day: '2026-12-06', studied: true },
      { day: '2026-12-07', studied: false },
      { day: '2026-12-08', studied: true },
    ],
  },
  decorators: [themed('light')],
};
/** A long run of studied days. */
export const LongRun: Story = {
  args: {
    days: Array.from({ length: 14 }, (_, i) => ({ day: new Date(Date.UTC(2026, 10, 25 + i)).toISOString().slice(0, 10), studied: true })),
  },
  decorators: [themed('light')],
};

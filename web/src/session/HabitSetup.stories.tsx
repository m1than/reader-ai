import type { Meta, StoryObj } from '@storybook/react-vite';
import { themed } from '../ui/story';
import { HabitSetup, type IntentionApi } from './HabitSetup';

// WEB-SESSION FR-SESSION-12: the habit setup, empty and prefilled from the plan's prefill (a saved intention shows its own).
const saved = async () => ({ status: 200 });
const meta = {
  title: 'Session/HabitSetup',
  component: HabitSetup,
  args: {
    courseId: '11111111-1111-4111-8111-111111111111',
    api: { getIntention: async () => ({ intention: null, prefill: {} }), putIntention: saved } satisfies IntentionApi,
  },
} satisfies Meta<typeof HabitSetup>;
export default meta;

type Story = StoryObj<typeof meta>;
export const Light: Story = { decorators: [themed('light')] };
export const Dark: Story = { decorators: [themed('dark')] };
/** Prefilled from the plan's prefill: the obstacle and the if-then. */
export const Prefilled: Story = {
  args: {
    api: {
      getIntention: async () => ({ intention: null, prefill: { obstacle: 'Phone on the table', if_then: 'If the kettle boils, then I open the lesson.' } }),
      putIntention: saved,
    },
  },
  decorators: [themed('light')],
};
/** A saved intention: its cue time and place show. */
export const Saved: Story = {
  args: {
    api: {
      getIntention: async () => ({ intention: { cue_time: '07:30', place: 'Kitchen table', stack: null, obstacle: null, if_then: null } }),
      putIntention: saved,
    },
  },
  decorators: [themed('light')],
};

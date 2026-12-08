import type { Meta, StoryObj } from '@storybook/react-vite';
import { themed, withRouter, withServices } from '../ui/story';
import type { Step } from './next-step';
import { StepView } from './Home';

// WEB-SESSION FR-SESSION-4: the home's one step, by kind (the recall step loads its card's revision; these stories give
// the review, resume and none steps, which need no revision).
const line = { minutes: 30, two_minute: false };
const resume: Step = {
  kind: 'resume',
  course_id: '11111111-1111-4111-8111-111111111111',
  source: 'fallback',
  lesson_id: 'a1000000-0000-4000-8000-000000000001',
  cell_id: 'lab-a1',
  item_id: null,
  target: 'lab',
  minutes_line: line,
};
const review: Step = {
  kind: 'review',
  course_id: '11111111-1111-4111-8111-111111111111',
  route_id: '0d'.repeat(32),
  route: {
    id: '0d'.repeat(32),
    action: 'review',
    concepts: ['quorum'],
    items: [],
    minutes: 1,
    optional: false,
    statement_id: '5b'.repeat(32),
    offered_from: '2026-12-07',
  },
  minutes_line: line,
};

const meta = {
  title: 'Session/Home',
  component: StepView,
  args: { step: resume, courseId: '11111111-1111-4111-8111-111111111111', openLesson: async () => ({ session_id: 's1' }), onRated: () => undefined },
  decorators: [withRouter, withServices({})],
} satisfies Meta<typeof StepView>;
export default meta;

type Story = StoryObj<typeof meta>;
export const Light: Story = { decorators: [withRouter, withServices({}), themed('light')] };
export const Dark: Story = { decorators: [withRouter, withServices({}), themed('dark')] };
/** A first-time learner: the fallback lab, the minutes line. */
export const FirstTimeResume: Story = { decorators: [withRouter, withServices({}), themed('light')] };
/** A missed yesterday: the two-minute version. */
export const TwoMinuteVersion: Story = { args: { step: { ...resume, minutes_line: { minutes: 2, two_minute: true } } }, decorators: [themed('light')] };
/** An offered review: Start runs in place. */
export const ReviewStep: Story = { args: { step: review }, decorators: [withRouter, withServices({}), themed('light')] };
/** No published lesson, the owner: a link to import. */
export const NoneOwner: Story = {
  args: { step: { kind: 'none', course_id: null, import_link: true, link: '/import', minutes_line: null } },
  decorators: [withRouter, withServices({}), themed('light')],
};
/** No published lesson, a learner: no import link. */
export const NoneLearner: Story = {
  args: { step: { kind: 'none', course_id: null, import_link: false, minutes_line: null } },
  decorators: [withRouter, withServices({}), themed('light')],
};

// WEB-AUTHORING FR-AUTHORING-2, -3, -5, -6, -12 (VEC-AUTHORING-2 refusals): the G1 screen in each state, Light and Dark.
// The screens take their port as a prop, so each story answers from a fake port (no network).
import type { Decorator, Meta, StoryObj } from '@storybook/react-vite';
import { userEvent, within } from 'storybook/test';
import { themed, withoutEventSource } from '../../ui/story';
import { apiError, EMPTY, fakePort, member, proposal } from '../testkit';
import { SectorsReview } from './SectorsReview';

const MEMBERS = [member('L01', 'w01', 'Введение в циклы'), member('L02', 'w02', 'Fixture lesson W02')];
const approved = { version: 1, sectors: [{ id: 'basics', title: 'Basics', lessons: ['L01', 'L02'] }], approved_at: '2026-12-07T10:00:00Z' };

const withPort =
  (port: ReturnType<typeof fakePort>): Decorator =>
  () => <SectorsReview courseId="c-fixture" port={port} />;

const meta = { title: 'Authoring/SectorsReview', component: SectorsReview, args: { courseId: 'c-fixture', port: fakePort() }, beforeEach: withoutEventSource } satisfies Meta<typeof SectorsReview>;
export default meta;

type Story = StoryObj<typeof meta>;
const ready = (over: Record<string, unknown>) => fakePort({ sectors: async () => ({ approved: null, proposals: [], lessons: MEMBERS, ...over }) });

export const NoneApprovedLight: Story = { decorators: [withPort(ready({ proposals: [proposal()] })), themed('light')] };
export const NoneApprovedDark: Story = { decorators: [withPort(ready({ proposals: [proposal()] })), themed('dark')] };
export const ApprovedWithNewer: Story = { decorators: [withPort(ready({ approved, proposals: [proposal({ id: 'p-2' })] })), themed('light')] };
export const Stale: Story = {
  decorators: [withPort(ready({ proposals: [proposal({ sectors: [{ id: 'a', title: 'A', lessons: ['L01'] }] })] })), themed('light')],
};
export const DeletedLesson: Story = {
  decorators: [withPort(ready({ approved, lessons: [MEMBERS[1]!] })), themed('light')],
};
export const Archived: Story = {
  decorators: [withPort(fakePort({ sectors: async () => Promise.reject(apiError(409, 'lesson_inactive')) })), themed('light')],
};
export const Drafting: Story = { decorators: [withPort(ready({ proposals: [proposal({ state: 'drafting', sectors: [] })] })), themed('light')] };
export const Refused: Story = {
  decorators: [withPort(ready({ proposals: [proposal({ state: 'refused', refused: 'daily_budget_exhausted', sectors: [] })] })), themed('light')],
};
export const Failed: Story = { decorators: [withPort(ready({ proposals: [proposal({ state: 'failed', sectors: [] })] })), themed('light')] };
export const Empty: Story = { decorators: [withPort(fakePort({ sectors: async () => EMPTY })), themed('light')] };
export const Loading: Story = { decorators: [withPort(fakePort({ sectors: () => new Promise(() => undefined) })), themed('light')] };
export const ReadError: Story = {
  decorators: [withPort(fakePort({ sectors: async () => Promise.reject(apiError(500, 'internal')) })), themed('light')],
};
export const ConfirmDialog: Story = {
  decorators: [withPort(ready({ proposals: [proposal()] })), themed('light')],
  // Opens the confirm that a proposal would be replaced (FR-AUTHORING-5).
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole('button', { name: 'Propose sectors' }));
  },
};
// The Dark twin of each state above (FR-AUTHORING-14: every state Light and Dark).
export const ApprovedWithNewerDark: Story = { decorators: [withPort(ready({ approved, proposals: [proposal({ id: 'p-2' })] })), themed('dark')] };
export const StaleDark: Story = {
  decorators: [withPort(ready({ proposals: [proposal({ sectors: [{ id: 'a', title: 'A', lessons: ['L01'] }] })] })), themed('dark')],
};
export const DeletedLessonDark: Story = { decorators: [withPort(ready({ approved, lessons: [MEMBERS[1]!] })), themed('dark')] };
export const ArchivedDark: Story = {
  decorators: [withPort(fakePort({ sectors: async () => Promise.reject(apiError(409, 'lesson_inactive')) })), themed('dark')],
};
export const DraftingDark: Story = { decorators: [withPort(ready({ proposals: [proposal({ state: 'drafting', sectors: [] })] })), themed('dark')] };
export const RefusedDark: Story = {
  decorators: [withPort(ready({ proposals: [proposal({ state: 'refused', refused: 'daily_budget_exhausted', sectors: [] })] })), themed('dark')],
};
export const FailedDark: Story = { decorators: [withPort(ready({ proposals: [proposal({ state: 'failed', sectors: [] })] })), themed('dark')] };
export const EmptyDark: Story = { decorators: [withPort(fakePort({ sectors: async () => EMPTY })), themed('dark')] };
export const LoadingDark: Story = { decorators: [withPort(fakePort({ sectors: () => new Promise(() => undefined) })), themed('dark')] };
export const ReadErrorDark: Story = {
  decorators: [withPort(fakePort({ sectors: async () => Promise.reject(apiError(500, 'internal')) })), themed('dark')],
};
// A decision in flight: Approve is disabled and its reason line shows (INV-AUTHORING-1, FR-AUTHORING-3).
export const InFlight: Story = {
  decorators: [withPort(fakePort({ sectors: async () => ({ approved: null, proposals: [proposal()], lessons: MEMBERS }), decide: () => new Promise(() => undefined) })), themed('light')],
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole('button', { name: 'Approve' }));
  },
};
export const ConfirmDialogDark: Story = {
  decorators: [withPort(ready({ proposals: [proposal()] })), themed('dark')],
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole('button', { name: 'Propose sectors' }));
  },
};
export const InFlightDark: Story = {
  decorators: [withPort(fakePort({ sectors: async () => ({ approved: null, proposals: [proposal()], lessons: MEMBERS }), decide: () => new Promise(() => undefined) })), themed('dark')],
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole('button', { name: 'Approve' }));
  },
};

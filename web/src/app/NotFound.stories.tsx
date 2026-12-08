import type { Meta, StoryObj } from '@storybook/react-vite';
import { themed, withRouter } from '../ui/story';
import { NotFound } from './NotFound';

// WEB-UI FR-UI-3: the not-found view (a bad address, a bad session route id).
const meta = {
  title: 'App/NotFound',
  component: NotFound,
  decorators: [withRouter],
} satisfies Meta<typeof NotFound>;
export default meta;

type Story = StoryObj<typeof meta>;
export const Light: Story = { decorators: [withRouter, themed('light')] };
export const Dark: Story = { decorators: [withRouter, themed('dark')] };

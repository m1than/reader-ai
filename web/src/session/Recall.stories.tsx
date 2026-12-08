import type { Meta, StoryObj } from '@storybook/react-vite';
import { themed } from '../ui/story';
import { RecallDeck, type DeckApi } from './Recall';

// WEB-SESSION FR-SESSION-7: the recall deck with a card hidden, and the deck empty (the next due day from the server).
const card = { lesson_id: 'a1000000-0000-4000-8000-000000000001', cell_id: 'recall-a1', revision_sha256: 'a1'.repeat(32), due: '2026-12-08' };
const noop = async () => ({});
const api = (cards: (typeof card)[], nextCards: { due: string }[] = []): DeckApi => ({
  due: async () => ({ day: '2026-12-08', due_count: cards.length, reviewed_today: 2, cards }),
  cards: async () => ({ day: '2026-12-08', rated_count: 1, cards: nextCards.map((c) => ({ ...card, due: c.due })) }),
  openSession: async () => ({ session_id: 's1', session_kind: 'lesson', lesson_id: card.lesson_id, revision_sha256: null, diagram_roles: null, rules_version: 1, registry_version: 1, served: [] }),
  endSession: noop,
  postEvent: async () => ({ status: 'inserted' }),
  // The card's revision, given to the story: no network call.
  revision: async () => ({ cells: [{ id: card.cell_id, metadata: { reader: { kind: 'recall', front: 'What does a quorum guarantee?', back: 'Any two quorums share a node.' } } }] }),
});

const meta = {
  title: 'Session/Recall',
  component: RecallDeck,
  args: { courseId: '11111111-1111-4111-8111-111111111111', api: api([card]) },
} satisfies Meta<typeof RecallDeck>;
export default meta;

type Story = StoryObj<typeof meta>;
export const Light: Story = { decorators: [themed('light')] };
export const Dark: Story = { decorators: [themed('dark')] };
/** The deck empty: the server lists no due card and names the next due day. */
export const Empty: Story = {
  args: { api: api([], [{ due: '2026-12-11' }]) },
  decorators: [themed('light')],
};

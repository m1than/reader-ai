// WEB-KB FR-KBUI-1, FR-KBUI-2: the G2 concept review in Light and Dark with two batches, Empty, and a batch with
// maximum-length values (VEC-KBUI-1's `long`), which opens its details on Review.
import type { Decorator, Meta, StoryObj } from '@storybook/react-vite';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { userEvent, within } from 'storybook/test';
import { createApi } from '../app/api';
import { ServicesContext } from '../app/context';
import { stubFetch, themed } from '../ui/story';
import { ConceptsPage } from './ConceptsPage';

const B1 = '11111111-1111-4111-8111-111111111111';
const B2 = '22222222-2222-4222-8222-222222222222';
const two = {
  version: 3,
  batches: [
    { id: B1, lesson_id: null, lesson_title: null, created_at: '2026-12-01T08:00:00+00:00', concepts: 1, aliases: 0, edges: 0 },
    {
      id: B2,
      lesson_id: '33333333-3333-4333-8333-333333333333',
      lesson_title: 'Урок 2. Иерархические кошельки',
      created_at: '2026-12-02T09:30:00+00:00',
      concepts: 3,
      aliases: 1,
      edges: 2,
    },
  ],
};
const detail = {
  id: B2,
  concepts: [
    { id: 'con:bip-32', label: 'BIP-32' },
    { id: 'con:hardened-derivation', label: 'Усиленная деривация' },
    { id: 'con:seed', label: 'Seed' },
  ],
  aliases: [{ alias: 'hd wallet', concept_id: 'con:bip-32' }],
  edges: [
    { concept_id: 'con:hardened-derivation', requires_id: 'con:bip-32', source: 'BIP-32, section Child key derivation' },
    { concept_id: 'con:bip-32', requires_id: 'con:seed', source: null },
  ],
  dropped: [{ version: 4, kind: 'edge', item: ['con:seed', 'con:hardened-derivation'], reason: 'cycle' }],
  restored: [],
};
const longId = `con:${'a'.repeat(60)}`;
const long = {
  id: B1,
  concepts: [{ id: longId, label: `L${'l'.repeat(199)}` }],
  aliases: [],
  edges: [{ concept_id: longId, requires_id: 'con:seed', source: `S${'s'.repeat(499)}` }],
  dropped: [],
  restored: [],
};

const withKb =
  (routes: Record<string, unknown>): Decorator =>
  (Story) => {
    const http = { fetch: stubFetch(routes), onUnauthorized: () => undefined };
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const services = { api: createApi(http), http, notify: () => undefined, navigateAway: () => undefined };
    return (
      <ServicesContext.Provider value={services}>
        <QueryClientProvider client={client}>
          <Story />
        </QueryClientProvider>
      </ServicesContext.Provider>
    );
  };

const routes = { '/api/kb/batches': two, [`/api/kb/batches/${B2}`]: detail, [`/api/kb/batches/${B1}`]: long };

const meta = { title: 'KB/ConceptsPage', component: ConceptsPage } satisfies Meta<typeof ConceptsPage>;
export default meta;

type Story = StoryObj<typeof meta>;
export const Light: Story = { decorators: [withKb(routes), themed('light')] };
export const Dark: Story = { decorators: [withKb(routes), themed('dark')] };
export const Empty: Story = { decorators: [withKb({ '/api/kb/batches': { version: 0, batches: [] } }), themed('light')] };
export const LongValues: Story = {
  decorators: [withKb({ ...routes, '/api/kb/batches': { version: 3, batches: [two.batches[0]] } }), themed('light')],
  // Opens the details, so the 64-character id and the 500-character source are laid out (FR-KBUI-2).
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole('button', { name: /^Review / }));
  },
};

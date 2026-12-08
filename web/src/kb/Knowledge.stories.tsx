// WEB-KB FR-KBUI-5..10: the knowledge pages in Light and Dark (the map with a nested sector, a three-level sector, a
// finding with eight citations, the review queue, the book turned around and the download link). Each page is mounted
// with the shell's services over a stub fetch and a memory router, as the pages run in the app.
import type { Decorator, Meta, StoryObj } from '@storybook/react-vite';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { userEvent, within } from 'storybook/test';
import { createApi } from '../app/api';
import { ServicesContext } from '../app/context';
import { stubFetch, themed, withRouter } from '../ui/story';
import { BookPage, BookPickerPage } from './BookPages';
import { DownloadKnowledge } from './DownloadKnowledge';
import { FindingPage } from './FindingPage';
import { ReviewPage } from './ReviewPage';
import { SectorPage } from './SectorPage';
import { SectorsPage } from './SectorsPage';

const OWNER = { id: '0b5c1f3e-6d2a-4f7e-9a41-2c8d5e7f9b10', handle: 'ivan', role: 'owner', display_name: 'Ivan', consent: { evaluation: true, tuning: false } };
const LEARNER = { ...OWNER, handle: 'lc-1a2b', role: 'learner', display_name: 'Анна' };
const MATERIAL = '3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b';
const FINDING = '1b2c3d4e-5f60-4a7b-8c9d-0e1f2a3b4c5d';
const WALLETS = 'bitcoin/wallets/hd';

const finding = {
  id: FINDING,
  kind: 'definition',
  body: 'Усиленная деривация не позволяет вывести дочерний закрытый ключ из открытого ключа родителя.',
  origin: 'pipeline',
  author: 'agent',
  status: 'reviewed',
  state: 'active',
  verified: true,
  credibility: 5,
  lesson_id: null,
  cell_id: null,
  sectors: [WALLETS],
  concepts: ['con:hardened-derivation'],
  created_at: '2026-12-03T10:00:00+00:00',
  decided_at: '2026-12-03T12:00:00+00:00',
  superseded_by: [],
  citations: Array.from({ length: 8 }, (_, i) => ({
    spn: `spn:${MATERIAL}:p${12 + i}:0-240`,
    quote_sha256: String(i + 1).repeat(64).slice(0, 64),
    live: i !== 6,
  })),
  links: [{ id: 'aaaaaaaa-0000-4000-8000-000000000001', type: 'supports', direction: 'out', other: { finding: '2c3d4e5f-6071-4b8c-9d0e-1f2a3b4c5d6e' } }],
};
const sector = {
  id: WALLETS,
  title: 'Иерархические кошельки',
  origin: 'taxonomy',
  parent: 'bitcoin/wallets',
  children: [],
  related: ['cryptography'],
  findings: [{ ...finding, citations: undefined, links: undefined, superseded_by: undefined }],
  findings_total: 1,
};
const top = {
  sectors: [
    { id: 'bitcoin', title: 'Bitcoin', origin: 'taxonomy', children: 2, findings: 5 },
    { id: 'cryptography', title: 'Криптография', origin: 'finding', children: 0, findings: 1 },
  ],
};
const review = {
  proposed: [{ ...finding, id: '8293a4b5-c6d7-4b4c-9d5e-6f708192a3b4', kind: 'conclusion', state: 'proposed', decided_at: null }],
  orphaned: [{ ...finding, id: 'a4b5c6d7-e8f9-4d6e-9f70-8192a3b4c5d6', kind: 'measurement', state: 'orphaned', lesson_id: null }],
  proposed_total: 1,
  orphaned_total: 1,
};
const turned = {
  material: MATERIAL,
  registry_version: 4,
  sections: [
    { seq: 0, level: 1, title: 'Глава 1. Ключи', pages: [1, 20], findings: 0, sectors: [], concepts: [], mark: 'no_findings', missing: [] },
    { seq: 1, level: 3, title: '1.2.1 Hardened derivation', pages: [13, 15], findings: 2, sectors: [WALLETS], concepts: [], mark: 'prerequisite', missing: [{ concept: 'con:extended-keys', sectors: [WALLETS] }] },
    { seq: 2, level: 9, title: '1.3.1.1.1.1.1.1 A very deep heading', pages: null, findings: 0, sectors: [], concepts: [], mark: 'read', missing: [] },
  ],
};
const routes = {
  '/api/me': OWNER,
  '/api/kb/sectors': top,
  '/api/kb/sectors?parent=bitcoin': { sectors: [{ id: 'bitcoin/wallets', title: 'Wallets', origin: 'taxonomy', children: 0, findings: 1 }] },
  [`/api/kb/sector?id=${encodeURIComponent(WALLETS)}`]: sector,
  [`/api/kb/findings/${FINDING}`]: finding,
  '/api/kb/review': review,
  [`/api/kb/turned?material=${MATERIAL}`]: turned,
  '/api/materials': { materials: [{ sha256: MATERIAL, title: 'Книга о кошельках', status: 'imported', page_count: 412, language: 'ru' }] },
};

const withServices =
  (extra: Record<string, unknown> = {}): Decorator =>
  (Story) => {
    const http = { fetch: stubFetch({ ...routes, ...extra }), onUnauthorized: () => undefined };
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

const meta = { title: 'KB/Knowledge', decorators: [withRouter] } satisfies Meta;
export default meta;
type Story = StoryObj<typeof meta>;

export const MapLight: Story = { render: () => <SectorsPage />, decorators: [withServices(), themed('light')] };
export const MapDark: Story = { render: () => <SectorsPage />, decorators: [withServices(), themed('dark')] };
export const MapEmpty: Story = { render: () => <SectorsPage />, decorators: [withServices({ '/api/kb/sectors': { sectors: [] } }), themed('light')] };
export const SectorLight: Story = { render: () => <SectorPage id={WALLETS} />, decorators: [withServices(), themed('light')] };
export const SectorDark: Story = { render: () => <SectorPage id={WALLETS} />, decorators: [withServices(), themed('dark')] };
export const SectorEmpty: Story = {
  render: () => <SectorPage id="my-notes" />,
  decorators: [withServices({ '/api/kb/sector?id=my-notes': { ...sector, id: 'my-notes', origin: 'user', findings: [], findings_total: 0 } }), themed('light')],
};
export const FindingLight: Story = { render: () => <FindingPage findingId={FINDING} />, decorators: [withServices(), themed('light')] };
export const FindingDark: Story = { render: () => <FindingPage findingId={FINDING} />, decorators: [withServices(), themed('dark')] };
export const ReviewLight: Story = { render: () => <ReviewPage />, decorators: [withServices(), themed('light')] };
export const ReviewDark: Story = { render: () => <ReviewPage />, decorators: [withServices(), themed('dark')] };
export const ReviewEmpty: Story = {
  render: () => <ReviewPage />,
  decorators: [withServices({ '/api/kb/review': { proposed: [], orphaned: [], proposed_total: 0, orphaned_total: 0 } }), themed('light')],
};
export const BookPicker: Story = { render: () => <BookPickerPage />, decorators: [withServices(), themed('light')] };
export const BookLight: Story = { render: () => <BookPage material={MATERIAL} />, decorators: [withServices(), themed('light')] };
export const BookDark: Story = { render: () => <BookPage material={MATERIAL} />, decorators: [withServices(), themed('dark')] };
export const DownloadLight: Story = { render: () => <DownloadKnowledge />, decorators: [themed('light')] };
export const DownloadDark: Story = { render: () => <DownloadKnowledge />, decorators: [themed('dark')] };

// FR-KBUI-7's stories: the real maximum body (240 characters, SRV-KB FINDING_CHARS), a 4,000-character stress body, a
// superseded finding, the learner's view (no passage button), and a finding with eight citations.
const body240 = `Усиленная деривация защищает дочерние ключи. ${'Ключ '.repeat(38)}`.slice(0, 240);
const body4000 = 'Стресс-текст для проверки переноса строк. '.repeat(120).slice(0, 4000);
export const FindingBody240: Story = {
  render: () => <FindingPage findingId={FINDING} />,
  decorators: [withServices({ [`/api/kb/findings/${FINDING}`]: { ...finding, body: body240 } }), themed('light')],
};
export const FindingBodyStress: Story = {
  render: () => <FindingPage findingId={FINDING} />,
  decorators: [withServices({ [`/api/kb/findings/${FINDING}`]: { ...finding, body: body4000 } }), themed('dark')],
};
export const FindingSuperseded: Story = {
  render: () => <FindingPage findingId={FINDING} />,
  decorators: [
    withServices({
      [`/api/kb/findings/${FINDING}`]: { ...finding, state: 'superseded', superseded_by: ['718293a4-b5c6-4a3b-8c4d-5e6f708192a3'] },
    }),
    themed('light'),
  ],
};
export const FindingLearner: Story = {
  render: () => <FindingPage findingId={FINDING} />,
  decorators: [withServices({ '/api/me': LEARNER }), themed('light')],
};

// FR-KBUI-8's busy row: the decision's request is held, so the row's buttons stay disabled while the story is open.
const holdingPosts =
  (): Decorator =>
  (Story) => {
    const base = stubFetch({ ...routes });
    const http = {
      fetch: (async (input: RequestInfo | URL, init?: RequestInit) =>
        init?.method === 'POST' ? new Promise<Response>(() => undefined) : base(input, init)) as typeof fetch,
      onUnauthorized: () => undefined,
    };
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
export const ReviewBusy: Story = {
  render: () => <ReviewPage />,
  decorators: [holdingPosts(), themed('light')],
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole('button', { name: /^Accept conclusion 1$/ }));
  },
};

// FR-KBUI-9's book: all five marks, a level-9 section, and an empty outline.
const fiveMarks = {
  ...turned,
  sections: ['no_findings', 'no_concepts', 'skim', 'prerequisite', 'read'].map((mark, i) => ({
    seq: i,
    level: 1,
    title: `Раздел ${i + 1}`,
    pages: [i + 1, i + 2],
    findings: i,
    sectors: [WALLETS],
    concepts: [],
    mark,
    missing: mark === 'prerequisite' ? [{ concept: 'con:extended-keys', sectors: [WALLETS] }] : [],
  })),
};
export const BookFiveMarks: Story = {
  render: () => <BookPage material={MATERIAL} />,
  decorators: [withServices({ [`/api/kb/turned?material=${MATERIAL}`]: fiveMarks }), themed('light')],
};
export const BookEmptyOutline: Story = {
  render: () => <BookPage material={MATERIAL} />,
  decorators: [withServices({ [`/api/kb/turned?material=${MATERIAL}`]: { ...turned, sections: [] } }), themed('dark')],
};
export const LearnerSectorMap: Story = {
  render: () => <SectorsPage />,
  decorators: [withServices({ '/api/me': LEARNER }), themed('dark')],
};

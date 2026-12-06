// WEB-DIAGRAM FR-DIAGRAM-17: each role (English and Russian labels), a graph item before and after its outcome, the
// load-failure fallback and a refused spec. Built by `npm run build-storybook` with the patch plugin; no learner
// session, so nothing is posted.
import type { Meta, StoryObj } from '@storybook/react-vite';
import { userEvent, within } from 'storybook/test';
import lesson from '../../../spec/fixtures/WEB-DIAGRAM/lesson.json';
import { themed } from '../ui/story';
import { DiagramView } from './DiagramView';
import { type GraphItem, GraphAnswer } from './GraphAnswer';
import { diff } from './diff';
import type { Post } from './events';
import { DiagramFallback } from './parts';
import { type DiagramSpec, type Pair, graphKey } from './spec';

const diagrams = lesson.metadata.reader.diagrams as unknown as DiagramSpec[];
const byId = (id: string) => diagrams.find((d) => d.id === id) as DiagramSpec;
const noPost: Post = async () => new Response(null, { status: 204 });
const graphSpec = byId('dia:synthetic-graph');
const item: GraphItem = { cell_id: 'd01-check', item_id: 'g1', answer: { type: 'graph', diagram: 'dia:synthetic-graph', rel: 'causes' } };
const submit = async (pairs: Pair[]) => diff(pairs, graphKey(graphSpec, 'causes')).outcome;

const meta: Meta<typeof DiagramView> = {
  title: 'Diagram/DiagramView',
  component: DiagramView,
  decorators: [themed('light')],
  args: { cellId: 'd01-cache', sessionId: null, post: noPost, lang: 'en' },
};
export default meta;
type Story = StoryObj<typeof DiagramView>;

export const Worked: Story = { args: { spec: byId('dia:synthetic-cache'), role: 'worked' } };
export const WorkedDark: Story = { args: { spec: byId('dia:synthetic-cache'), role: 'worked' }, decorators: [themed('dark')] };
export const CompletionRussian: Story = { args: { spec: byId('dia:synthetic-water'), role: 'completion', lang: 'ru', cellId: 'd01-water' } };
export const Draw: Story = { args: { spec: byId('dia:synthetic-sets'), role: 'draw', cellId: 'd01-sets' } };
export const NoneRussian: Story = { args: { spec: byId('dia:synthetic-max'), role: 'none', lang: 'ru', cellId: 'd01-max' } };
export const RefusedSpec: Story = { args: { spec: { id: 'dia:x', nodes: [], edges: [] }, role: 'worked' } };

export const GraphBefore: StoryObj<typeof GraphAnswer> = {
  render: () => <GraphAnswer item={item} spec={graphSpec} lang="en" submit={submit} />,
};
export const GraphAfter: StoryObj<typeof GraphAnswer> = {
  render: () => <GraphAnswer item={item} spec={graphSpec} lang="en" submit={submit} />,
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole('button', { name: 'Submit' }));
  },
};
export const LoadFailed: StoryObj<typeof DiagramFallback> = {
  render: () => <DiagramFallback spec={byId('dia:synthetic-cache')} view="worked" lang="en" line="load_failed" />,
};
export const RefusedScene: StoryObj<typeof DiagramFallback> = {
  render: () => <DiagramFallback spec={byId('dia:synthetic-water')} view="completion" lang="ru" line="invalid" />,
};

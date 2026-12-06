// WEB-DIAGRAM harness entry (spec header "the harness"): a production build with the patch plugin that mounts the case
// named by `?case=` (cases.ts) under the app's CSP, beside a text field outside every canvas container. `?ui=ru` sets
// the interface language. Never imported by shipped code; never served by Caddy.
import '@acme/ui/styles.css';
import '../../src/ui/tokens/calm.css';
import '../../src/ui/app.css';
import '../../src/ui/ru-loaders';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import lesson from '../../../spec/fixtures/WEB-DIAGRAM/lesson.json';
import specs from '../../../spec/fixtures/WEB-DIAGRAM/specs.json';
import type { CanvasHandle } from '../../src/diagram/Canvas';
import { DiagramView } from '../../src/diagram/DiagramView';
import { type GraphItem, GraphAnswer } from '../../src/diagram/GraphAnswer';
import { diff } from '../../src/diagram/diff';
import { fetchPost } from '../../src/diagram/events';
import { type DiagramSpec, type Pair, graphKey } from '../../src/diagram/spec';
import { I18nProvider } from '../../src/ui/i18n';
import { CASES, type Case, type Mount } from './cases';

const params = new URLSearchParams(window.location.search);
const theCase: Case = CASES[params.get('case') ?? 'all'] ?? (CASES['all'] as Case);
const ui = params.get('ui') === 'ru' ? ['ru'] : ['en'];
const SESSION = '7c1e9a52-3b0d-4f6e-8a21-5d9c0b7e4f13';

const diagrams = lesson.metadata.reader.diagrams as unknown as DiagramSpec[];
const byId = (id: string) => diagrams.find((d) => d.id === id);
const fromSpecs = (name: string) => (specs.valid as Record<string, unknown>)[name];
const checkCell = lesson.cells.find((c) => c.id === 'd01-check');
const graphItemJson = (checkCell?.metadata.reader as { items: { id: string; answer: GraphItem['answer'] }[] }).items[0];
const graphItem: GraphItem = { cell_id: 'd01-check', item_id: graphItemJson?.id ?? 'g1', answer: graphItemJson!.answer };
const graphSpec = byId(graphItem.answer.diagram) as DiagramSpec;

// The canvases' handles, by mount, for the [browser] tests (they point at nodes and read the scene).
declare global {
  interface Window {
    __diagram?: Record<string, CanvasHandle>;
  }
}
const expose = (key: string) => (h: CanvasHandle) => {
  window.__diagram = { ...(window.__diagram ?? {}), [key]: h };
};

/** The harness grades as the server would (ADR-0047 Decision 3), after a short wait. */
const submit = async (pairs: Pair[]) => {
  await new Promise((r) => setTimeout(r, 50));
  return diff(pairs, graphKey(graphSpec, graphItem.answer.rel)).outcome;
};

function render(m: Mount, i: number) {
  if (m.kind === 'graph')
    return (
      <section key={i} data-case-mount="graph">
        <h2>Graph item</h2>
        <GraphAnswer item={graphItem} spec={graphSpec} lang={theCase.lang} submit={submit} onCanvas={expose('graph')} />
      </section>
    );
  if (m.kind === 'refused')
    return (
      <section key={i} data-case-mount="refused">
        <h2>Refused</h2>
        <DiagramView spec={(specs.invalid[0] as { spec: unknown }).spec} role="worked" lang="en" cellId="refused" sessionId={SESSION} post={fetchPost} />
      </section>
    );
  const s = m.source === 'specs' ? fromSpecs(m.diagram) : byId(m.diagram);
  return (
    <section key={i} data-case-mount={m.cell}>
      <h2>{m.cell}</h2>
      <DiagramView spec={s} role={m.role} lang={theCase.lang} cellId={m.cell} sessionId={SESSION} post={fetchPost} onCanvas={expose(m.cell)} />
    </section>
  );
}

createRoot(document.getElementById('root') as HTMLElement).render(
  <StrictMode>
    <I18nProvider languages={ui}>
      <main className="harness">
        <h1>{theCase.title}</h1>
        <label>
          Notes outside the canvas
          <textarea data-testid="outside" rows={2} />
        </label>
        {theCase.mounts.map(render)}
      </main>
    </I18nProvider>
  </StrictMode>,
);

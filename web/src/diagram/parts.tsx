// WEB-DIAGRAM: the parts DiagramView and GraphAnswer share — the canvas container with its lazy canvas (FR-DIAGRAM-1,
// FR-DIAGRAM-8 (c), FR-DIAGRAM-16), the keyboard form (FR-DIAGRAM-12), the counts of marks that are not edges, and the
// text equivalent. Imports asset-path.ts first, so the asset path and the window listeners exist before Canvas.tsx
// is imported.
import './asset-path';
import { Component, type ReactNode, Suspense, lazy, useCallback, useEffect, useId, useRef, useState } from 'react';
import { useLocale, useT } from '../ui/i18n';
import type { CanvasHandle, CanvasProps } from './Canvas';
import { CANVAS_ATTR, stopDrops } from './keys';
import en from './messages.en';
import { type Reading, type SceneElement, elementFaults } from './scene';
import { BLANK_LABEL, type CanvasRole, type DiagramSpec, type Lang, type Pair, type TextView, WORDS, accessibleName, toText } from './spec';

/** The lazy canvas chunk (FR-DIAGRAM-1); a module-level function so a test can make the import fail. */
export const loadCanvas = () => import('./Canvas');
const Canvas = lazy(loadCanvas);

export const useDiagramT = () => useT('diagram', en);
type DT = ReturnType<typeof useDiagramT>;

const themeNow = (): 'light' | 'dark' => {
  if (typeof document === 'undefined') return 'light';
  const t = document.documentElement.getAttribute('data-theme');
  if (t === 'light' || t === 'dark') return t;
  return typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
};

class LoadBoundary extends Component<{ fallback: ReactNode; children: ReactNode; onFail?: () => void }, { failed: boolean }> {
  override state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  override componentDidCatch() {
    this.props.onFail?.();
  }
  override render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

/** The collapsed text equivalent after every diagram (FR-DIAGRAM-16). */
export function TextEquivalent({ spec, view, lang, t, open = false }: { spec: DiagramSpec; view: TextView; lang: Lang; t: DT; open?: boolean }) {
  return (
    <details className="diagram-text" open={open}>
      <summary>{t('as_text')}</summary>
      <pre lang={lang}>{toText(spec, view, lang)}</pre>
    </details>
  );
}

/** FR-DIAGRAM-1, FR-DIAGRAM-8 (a): the line and the text equivalent, open, in place of the canvas. */
export function DiagramFallback({ spec, view, lang, line }: { spec: DiagramSpec; view: TextView; lang: Lang; line: 'invalid' | 'load_failed' }) {
  const t = useDiagramT();
  return (
    <div className="diagram-fallback">
      <p role="status">{t(line)}</p>
      <TextEquivalent spec={spec} view={view} lang={lang} t={t} open />
    </div>
  );
}

export interface CanvasBoxProps {
  spec: DiagramSpec;
  role: CanvasRole;
  lang: Lang;
  onReady?: (h: CanvasHandle) => void;
  onScene?: (elements: readonly SceneElement[]) => void;
  /** The text view shown when the canvas is refused or fails to load. */
  fallbackView: TextView;
  /** The canvas is gone (refused, given up or not loaded): the host withdraws its controls (FR-DIAGRAM-8 (a)). */
  onGone?: () => void;
}

/** The canvas container: it wraps one Excalidraw mount and nothing else (FR-DIAGRAM-8). */
export function CanvasBox({ spec, role, lang, onReady, onScene, fallbackView, onGone }: CanvasBoxProps) {
  const t = useDiagramT();
  const { lang: uiLang } = useLocale();
  const ref = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<'ok' | 'refused'>('ok');
  const [guards, setGuards] = useState(0);
  // What the scene holds, on the container (read by the [browser] tests; ids and counts only, never content).
  const [summary, setSummary] = useState({ elements: 0, faults: 0 });
  useEffect(() => (ref.current === null ? undefined : stopDrops(ref.current)), [state]);
  const scene = useCallback(
    (els: readonly SceneElement[]) => {
      const live = els.filter((e) => e.isDeleted !== true);
      setSummary({ elements: live.length, faults: live.filter((e) => elementFaults(e as unknown as Record<string, unknown>).length > 0).length });
      onScene?.(els);
    },
    [onScene],
  );
  const props: CanvasProps = {
    spec, role, lang, uiLang, theme: themeNow(),
    onRefused: () => {
      setState('refused');
      onGone?.();
    },
    onGuard: () => setGuards((n) => n + 1),
    onScene: scene,
    ...(onReady ? { onReady } : {}),
  };
  const fallback = (line: 'invalid' | 'load_failed') => <DiagramFallback spec={spec} view={fallbackView} lang={lang} line={line} />;
  if (state === 'refused') return fallback('invalid');
  return (
    <LoadBoundary fallback={fallback('load_failed')} {...(onGone ? { onFail: onGone } : {})}>
      <div
        ref={ref}
        className="diagram-canvas"
        role="group"
        aria-label={accessibleName(spec, role, t('name_prefix'))}
        lang={lang}
        {...{ [CANVAS_ATTR]: role === 'worked' ? 'view' : 'edit' }}
        data-guard-updates={guards}
        data-elements={summary.elements}
        data-faults={summary.faults}
      >
        <Suspense fallback={<p className="diagram-loading">{t('loading')}</p>}>
          <Canvas {...props} />
        </Suspense>
      </div>
    </LoadBoundary>
  );
}

/** Marks that are not edges, counted on screen (FR-DIAGRAM-12). */
export const looseCount = (r: Reading) => r.unbound_arrows + r.undirected_arrows + r.free_texts + r.new_shapes;
export function LooseCounts({ reading, t }: { reading: Reading; t: DT }) {
  const lines = [
    reading.unbound_arrows > 0 ? t('count.loose_arrows', { count: reading.unbound_arrows }) : null,
    reading.undirected_arrows > 0 ? t('count.undirected', { count: reading.undirected_arrows }) : null,
    reading.free_texts > 0 ? t('count.free_texts', { count: reading.free_texts }) : null,
    reading.new_shapes > 0 ? t('count.new_shapes', { count: reading.new_shapes }) : null,
  ].filter((x): x is string => x !== null);
  if (lines.length === 0) return null;
  return (
    <ul className="diagram-loose" aria-live="polite">
      {lines.map((l) => <li key={l}>{l}</li>)}
    </ul>
  );
}

/** The keyboard form: "A → B" from the given nodes, the verb in the course language; its list is the scene's pairs. */
/** Node names a view may show: a blank node is "?" ("?1", "?2" … when there are several), never its label. */
export const shownNames = (spec: DiagramSpec, blank: ReadonlySet<string>): Map<string, string> => {
  const blanks = spec.nodes.filter((n) => blank.has(n.id));
  return new Map(
    spec.nodes.map((n) => [n.id, blank.has(n.id) ? (blanks.length > 1 ? `${BLANK_LABEL}${blanks.indexOf(n) + 1}` : BLANK_LABEL) : n.label]),
  );
};

export function PairForm({
  spec, verb, pairs, onAdd, onRemove, t, blank = new Set(),
}: { spec: DiagramSpec; verb: string; pairs: readonly Pair[]; onAdd: (p: Pair) => void; onRemove: (p: Pair) => void; t: DT; blank?: ReadonlySet<string> }) {
  const id = useId();
  const first = spec.nodes[0]?.id ?? '';
  const second = spec.nodes[1]?.id ?? first;
  const [from, setFrom] = useState(first);
  const [to, setTo] = useState(second);
  const names = shownNames(spec, blank);
  const name = (n: string) => names.get(n) ?? n;
  return (
    <fieldset className="diagram-form">
      <legend>{t('form.legend')}</legend>
      <div className="diagram-form-row">
        <label htmlFor={`${id}-from`}>{t('form.from')}</label>
        <select id={`${id}-from`} value={from} onChange={(e) => setFrom(e.target.value)}>
          {spec.nodes.map((n) => <option key={n.id} value={n.id}>{name(n.id)}</option>)}
        </select>
        <span className="diagram-verb">→ {verb} →</span>
        <label htmlFor={`${id}-to`}>{t('form.to')}</label>
        <select id={`${id}-to`} value={to} onChange={(e) => setTo(e.target.value)}>
          {spec.nodes.map((n) => <option key={n.id} value={n.id}>{name(n.id)}</option>)}
        </select>
        <button type="button" className="acme-button" data-size="sm" disabled={from === to} onClick={() => onAdd([from, to])}>
          {t('form.add')}
        </button>
      </div>
      <p className="diagram-form-caption" id={`${id}-list`}>{t('form.list')}</p>
      {pairs.length === 0 ? (
        <p>{t('form.empty')}</p>
      ) : (
        <ul aria-labelledby={`${id}-list`}>
          {pairs.map(([a, b]) => (
            <li key={`${a}>${b}`}>
              <span>{name(a)} → {verb} → {name(b)}</span>{' '}
              <button type="button" className="acme-button" data-size="sm" data-variant="ghost" onClick={() => onRemove([a, b])}>
                {t('form.remove', { from: name(a), to: name(b) })}
              </button>
            </li>
          ))}
        </ul>
      )}
    </fieldset>
  );
}

/** The word for drawn arrows in a completion or draw view (no single relation is asked). */
export const arrowVerb = (lang: Lang): string => (lang === 'ru' ? 'ведёт к' : 'leads to');
/** The verb a graph item asks for. */
export const relVerb = (lang: Lang, rel: keyof (typeof WORDS)['en']): string => WORDS[lang][rel];

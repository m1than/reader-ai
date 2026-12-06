// WEB-DIAGRAM FR-DIAGRAM-12, FR-DIAGRAM-13: a cell diagram in its role (ADR-0047 Decision 5): worked, completion,
// draw, or none (a collapsed "Show diagram" that opens the worked view). Until SRV-LEARNER serves roles (ADR-0047
// Rework row 4) every host passes `worked`. Posts `diagram_shown` once per first display in a learner session and
// `diagram_drawn` on a completion's or draw's Check; with no session nothing is posted.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CanvasHandle } from './Canvas';
import { type HiddenEdge, diffDrawn, refusePairs } from './diff';
import { type Post, drawnEvent, postEvent, shownEvent } from './events';
import { CanvasBox, LooseCounts, PairForm, TextEquivalent, arrowVerb, looseCount, shownNames, useDiagramT } from './parts';
import { type Reading, type SceneElement, fromScene, withoutShown } from './scene';
import { type CanvasRole, type DiagramSpec, type Lang, type Pair, type Role, canvasRole, elementId, hiddenEdges, shownEdges, validate } from './spec';

export interface DiagramViewProps {
  /** The untrusted spec from the notebook metadata; validated here. */
  spec: unknown;
  role: Role;
  lang: Lang;
  cellId: string;
  /** The open learner session's id, or null (the owner's preview, G2, Storybook). */
  sessionId: string | null;
  post: Post;
  /** Optional: the canvas's handle once it is ready (the harness exposes it to the [browser] tests). */
  onCanvas?: (h: CanvasHandle) => void;
}

/** (session, cell, diagram) already posted as shown in this page: one diagram_shown per first display. */
const shownOnce = new Set<string>();

const emptyReading: Reading = { pairs: [], unbound_arrows: 0, undirected_arrows: 0, free_texts: 0, new_shapes: 0 };
const norm = (s: string) => s.trim().normalize('NFC');

export function DiagramView({ spec, role, lang, cellId, sessionId, post, onCanvas }: DiagramViewProps) {
  const t = useDiagramT();
  const checked = useMemo(() => validate(spec), [spec]);
  const [open, setOpen] = useState(role !== 'none');
  if (!checked.ok) return <p className="diagram-invalid" role="status">{t('invalid')}</p>;
  if (!open)
    return (
      <div className="diagram">
        <button type="button" className="acme-button" data-variant="secondary" aria-expanded="false" onClick={() => setOpen(true)}>
          {t('show')}
        </button>
      </div>
    );
  return (
    <OpenView spec={checked.value} role={canvasRole(checked.value, role)} lang={lang} cellId={cellId} sessionId={sessionId} post={post} {...(onCanvas ? { onCanvas } : {})} />
  );
}

function OpenView({
  spec, role, lang, cellId, sessionId, post, onCanvas,
}: { spec: DiagramSpec; role: CanvasRole; lang: Lang; cellId: string; sessionId: string | null; post: Post; onCanvas?: (h: CanvasHandle) => void }) {
  const t = useDiagramT();
  const handle = useRef<CanvasHandle | null>(null);
  const [elements, setElements] = useState<readonly SceneElement[]>([]);
  const [labels, setLabels] = useState<Record<string, string>>({});
  const [confirming, setConfirming] = useState(false);
  const [result, setResult] = useState<{ missing: number; reversed: number; extra: number } | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);

  useEffect(() => {
    if (sessionId === null) return;
    const key = `${sessionId}|${cellId}|${spec.id}`;
    if (shownOnce.has(key)) return;
    shownOnce.add(key);
    void postEvent(post, shownEvent(sessionId, cellId, spec.id));
  }, [sessionId, cellId, spec.id, post]);

  const onReady = useCallback((h: CanvasHandle) => {
    handle.current = h;
    onCanvas?.(h);
  }, [onCanvas]);
  const onScene = useCallback((els: readonly SceneElement[]) => setElements(els), []);
  const [gone, setGone] = useState(false);
  const onGone = useCallback(() => setGone(true), []);

  const editable = role !== 'worked';
  const reading = editable ? fromScene(withoutShown(elements, spec, role), spec) : emptyReading;
  const shownIds = useMemo(() => new Set(shownEdges(spec, role).map((e) => elementId(spec, e.id))), [spec, role]);
  const blank = useMemo(() => new Set(role === 'completion' ? spec.blank ?? [] : []), [spec, role]);
  const blankNodes = spec.nodes.filter((n) => blank.has(n.id));
  // What the view may show: a blank node is "?" and a blank edge is absent, so a field is named only by its
  // neighbours along the shown edges.
  const names = shownNames(spec, blank);
  const neighbours = (id: string) =>
    shownEdges(spec, role)
      .filter((e) => e.from === id || e.to === id)
      .map((e) => names.get(e.from === id ? e.to : e.from) ?? '')
      .filter((l) => l !== '')
      .join(', ');
  const fieldName = (id: string) =>
    neighbours(id) === '' ? t('blank.field_alone', { name: names.get(id) ?? '' }) : t('blank.field', { neighbours: neighbours(id) });

  const check = (force: boolean) => {
    const refused = refusePairs(reading.pairs, spec.nodes.map((n) => n.id));
    if (refused !== null) return setRefusal(refused);
    if (!force && looseCount(reading) > 0) return setConfirming(true);
    setConfirming(false);
    setRefusal(null);
    const hidden: HiddenEdge[] = hiddenEdges(spec, role).map((e) => ({ from: e.from, to: e.to, rel: e.rel }));
    setResult(diffDrawn(reading.pairs, hidden));
    if (sessionId !== null) void postEvent(post, drawnEvent(sessionId, cellId, spec.id, reading));
  };

  return (
    <div className="diagram" data-role={role}>
      <CanvasBox spec={spec} role={role} lang={lang} onReady={onReady} onScene={onScene} fallbackView={role} onGone={onGone} />
      {editable && !gone && (
        <div className="diagram-controls">
          {blankNodes.map((n) => {
            const typed = labels[n.id] ?? '';
            return (
              <p key={n.id} className="diagram-blank">
                <label>
                  {fieldName(n.id)}
                  <input type="text" value={typed} onChange={(e) => setLabels({ ...labels, [n.id]: e.target.value })} />
                </label>
                {result !== null && (
                  <span className="diagram-label-result">
                    {norm(typed) === norm(n.label) ? t('blank.correct', { label: n.label }) : t('blank.expected', { label: n.label })}
                  </span>
                )}
              </p>
            );
          })}
          <PairForm
            spec={spec}
            verb={arrowVerb(lang)}
            pairs={reading.pairs}
            onAdd={(p: Pair) => handle.current?.addPair(p)}
            onRemove={(p: Pair) => handle.current?.removePair(p, shownIds)}
            t={t}
            blank={blank}
          />
          <LooseCounts reading={reading} t={t} />
          {refusal !== null && <p role="alert">{t.maybe(`refused.${refusal}`, { max: 32 })}</p>}
          {confirming && looseCount(reading) > 0 ? (
            <p className="diagram-confirm" role="alert">
              {t('confirm')}{' '}
              <button type="button" className="acme-button" onClick={() => check(true)}>{t('submit_anyway')}</button>{' '}
              <button type="button" className="acme-button" data-variant="ghost" onClick={() => setConfirming(false)}>{t('cancel')}</button>
            </p>
          ) : (
            <button type="button" className="acme-button" onClick={() => check(false)}>{t('check')}</button>
          )}
          {result !== null && (
            <section className="diagram-reference" aria-label={t('reference')}>
              <p role="status">{t('result.counts', result)}</p>
              <CanvasBox spec={spec} role="worked" lang={lang} fallbackView="worked" />
              <TextEquivalent spec={spec} view="worked" lang={lang} t={t} />
            </section>
          )}
        </div>
      )}
      <TextEquivalent spec={spec} view={role} lang={lang} t={t} />
    </div>
  );
}

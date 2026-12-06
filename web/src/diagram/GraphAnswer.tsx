// WEB-DIAGRAM FR-DIAGRAM-12: the `graph` answer control (ADR-0047 Decision 3). The diagram's nodes with no edges; the
// learner draws on the canvas or adds pairs with the keyboard form, which edits the same scene; the pairs submitted
// are fromScene of it. The key stays hidden (the text equivalent lists the nodes only) until the host's `submit`
// resolves with the server's outcome; then the reference and Decision 3's counts are shown. Posts no diagram event.
import { useCallback, useMemo, useRef, useState } from 'react';
import type { CanvasHandle } from './Canvas';
import { type Outcome, diff, refusePairs } from './diff';
import { CanvasBox, LooseCounts, PairForm, TextEquivalent, looseCount, relVerb, useDiagramT } from './parts';
import { type Reading, type SceneElement, fromScene } from './scene';
import { type Lang, type Pair, type Rel, graphKey, validate } from './spec';

export interface GraphItem {
  cell_id: string;
  item_id: string;
  answer: { type: 'graph'; diagram: string; rel: Rel };
}
export interface GraphAnswerProps {
  item: GraphItem;
  /** The untrusted spec the item names; validated here. */
  spec: unknown;
  lang: Lang;
  /** The host posts the pairs as the answer's `response` and resolves to the server's outcome. */
  submit: (pairs: Pair[]) => Promise<Outcome>;
  /** Optional: the canvas's handle once it is ready (the harness exposes it to the [browser] tests). */
  onCanvas?: (h: CanvasHandle) => void;
}

export function GraphAnswer({ item, spec, lang, submit, onCanvas }: GraphAnswerProps) {
  const t = useDiagramT();
  const checked = useMemo(() => validate(spec), [spec]);
  const handle = useRef<CanvasHandle | null>(null);
  const [elements, setElements] = useState<readonly SceneElement[]>([]);
  const [pending, setPending] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [failed, setFailed] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<{ outcome: Outcome; pairs: Pair[] } | null>(null);
  const onReady = useCallback((h: CanvasHandle) => {
    handle.current = h;
    onCanvas?.(h);
  }, [onCanvas]);
  const onScene = useCallback((els: readonly SceneElement[]) => setElements(els), []);
  const [gone, setGone] = useState(false);
  const onGone = useCallback(() => setGone(true), []);

  if (!checked.ok || checked.value.id !== item.answer.diagram)
    return <p className="diagram-invalid" role="status">{t('invalid')}</p>;
  const s = checked.value;
  const reading: Reading = fromScene(elements, s);

  const send = async (force: boolean) => {
    const refused = refusePairs(reading.pairs, s.nodes.map((n) => n.id));
    if (refused !== null) return setRefusal(refused);
    setRefusal(null);
    if (!force && looseCount(reading) > 0) return setConfirming(true);
    setConfirming(false);
    setPending(true);
    setFailed(false);
    const pairs = reading.pairs.map((p) => [p[0], p[1]] as Pair);
    try {
      setOutcome({ outcome: await submit(pairs), pairs });
    } catch {
      setFailed(true);
    } finally {
      setPending(false);
    }
  };

  const counts = outcome === null ? null : diff(outcome.pairs, graphKey(s, item.answer.rel));
  return (
    <div className="diagram diagram-graph" data-role="graph">
      <CanvasBox spec={s} role="draw" lang={lang} onReady={onReady} onScene={onScene} fallbackView="graph-before" onGone={onGone} />
      {gone && outcome === null ? null : outcome === null ? (
        <div className="diagram-controls">
          <PairForm
            spec={s}
            verb={relVerb(lang, item.answer.rel)}
            pairs={reading.pairs}
            onAdd={(p) => handle.current?.addPair(p)}
            onRemove={(p) => handle.current?.removePair(p, new Set())}
            t={t}
          />
          <LooseCounts reading={reading} t={t} />
          {refusal !== null && <p role="alert">{t.maybe(`refused.${refusal}`, { max: 32 })}</p>}
          {failed && <p role="alert">{t('send_failed')}</p>}
          {confirming && looseCount(reading) > 0 ? (
            <p className="diagram-confirm" role="alert">
              {t('confirm')}{' '}
              <button type="button" className="acme-button" disabled={pending} onClick={() => void send(true)}>{t('submit_anyway')}</button>{' '}
              <button type="button" className="acme-button" data-variant="ghost" onClick={() => setConfirming(false)}>{t('cancel')}</button>
            </p>
          ) : (
            <button type="button" className="acme-button" disabled={pending} onClick={() => void send(false)}>{t('submit')}</button>
          )}
        </div>
      ) : (
        <section className="diagram-reference" aria-label={t('reference')}>
          <p role="status">{t(`result.${outcome.outcome}`)}</p>
          {counts !== null && <p>{t('result.counts', { missing: counts.missing, reversed: counts.reversed, extra: counts.extra })}</p>}
          <CanvasBox spec={s} role="worked" lang={lang} fallbackView="graph-after" />
        </section>
      )}
      <TextEquivalent spec={s} view={outcome === null ? 'graph-before' : 'graph-after'} lang={lang} t={t} />
    </div>
  );
}

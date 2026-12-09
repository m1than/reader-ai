// WEB-DIAGRAM test support: a stand-in for Canvas.tsx (vi.mock('./Canvas')) that holds the scene the real converter
// builds and edits it with the same pure functions, so views, the keyboard form and events are tested in jsdom.
// `fakes` lets a test draw on a mounted canvas (replace its elements as the package would after a pointer stroke).
import './testing';
import { convertToExcalidrawElements } from '@excalidraw/excalidraw';
import { useEffect, useRef } from 'react';
import type { CanvasHandle, CanvasProps } from './Canvas';
import { type SceneElement, bindPair, freshArrowId, guard, pairArrowSkeleton, protectedIds, removePair, validateScene } from './scene';
import { elementId, toExcalidraw } from './spec';

export interface Fake {
  props: CanvasProps;
  elements: SceneElement[];
  /** As the package would after a learner's edit: run the guard, then report the scene. */
  draw: (next: SceneElement[]) => void;
}
export const fakes: Fake[] = [];

export default function FakeCanvas(props: CanvasProps) {
  const latest = useRef(props);
  latest.current = props;
  const { role } = props;
  useEffect(() => {
    const { spec, role, lang } = latest.current;
    const onReady = (h: CanvasHandle) => latest.current.onReady?.(h);
    const onScene = (els: readonly SceneElement[]) => latest.current.onScene?.(els);
    const onRefused = () => latest.current.onRefused?.();
    const onGuard = () => latest.current.onGuard?.();
    const built = toExcalidraw(spec, role, lang, convertToExcalidrawElements) as unknown as SceneElement[];
    if (!validateScene({ elements: built }).ok) {
      onRefused?.();
      return;
    }
    let baseline = built;
    let n = 0;
    const keep = protectedIds(spec, role);
    const fake: Fake = {
      props: latest.current,
      elements: built,
      draw: (next) => {
        const g = guard(next, baseline, keep);
        fake.elements = g.elements;
        if (g.changed) onGuard?.();
        onScene?.(fake.elements);
      },
    };
    const handle: CanvasHandle = {
      elements: () => fake.elements,
      centre: () => null,
      addPair: ([from, to]) => {
        const a = fake.elements.find((e) => e.id === elementId(spec, from));
        const b = fake.elements.find((e) => e.id === elementId(spec, to));
        if (a === undefined || b === undefined || from === to) return;
        n += 1;
        const [arrow] = convertToExcalidrawElements([pairArrowSkeleton(a, b, freshArrowId(spec, n))], { regenerateIds: false });
        fake.elements = bindPair(fake.elements, arrow as unknown as SceneElement, a.id, b.id);
        baseline = fake.elements;
        onScene?.(fake.elements);
      },
      removePair: (pair, exclude) => {
        fake.elements = removePair(fake.elements, spec, pair, exclude);
        baseline = fake.elements;
        onScene?.(fake.elements);
      },
    };
    fakes.push(fake);
    onReady(handle);
    onScene(fake.elements);
    return () => {
      fakes.splice(fakes.indexOf(fake), 1);
    };
  }, []);
  return <div data-testid="fake-canvas" data-role={role} />;
}

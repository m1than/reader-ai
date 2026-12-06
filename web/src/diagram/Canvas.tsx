// WEB-DIAGRAM FR-DIAGRAM-1: the one shipped module that imports the package's runtime, loaded only through
// React.lazy (DiagramView, GraphAnswer). It builds the scene from a validated spec (FR-DIAGRAM-5), refuses a scene
// validateScene refuses (FR-DIAGRAM-7, FR-DIAGRAM-8 (a)), mounts Excalidraw with every egress UI off (FR-DIAGRAM-10),
// re-measures the labels once the fonts are ready, and runs the in-session guard on every change (FR-DIAGRAM-9).
import { Excalidraw, MainMenu, convertToExcalidrawElements } from '@excalidraw/excalidraw';
import '@excalidraw/excalidraw/index.css';
import type { OrderedExcalidrawElement } from '@excalidraw/excalidraw/element/types';
import type { ExcalidrawImperativeAPI } from '@excalidraw/excalidraw/types';
import { useEffect, useMemo, useRef, useState } from 'react';
import './diagram.css';
import {
  type Protected, type SceneElement, bindPair, freshArrowId, guard, pairArrowSkeleton, protectedIds, removePair,
  validateScene,
} from './scene';
import { type CanvasRole, type DiagramSpec, type Lang, type Pair, elementId, toExcalidraw } from './spec';

export interface CanvasHandle {
  /** The scene's elements now. */
  elements(): readonly SceneElement[];
  /** Adds an arrow bound to both given nodes, one end arrowhead, a fresh id (FR-DIAGRAM-12). */
  addPair(pair: Pair): void;
  /** Removes every arrow that gives the pair, except the elements in `exclude`. */
  removePair(pair: Pair, exclude: ReadonlySet<string>): void;
}

export interface CanvasProps {
  spec: DiagramSpec;
  role: CanvasRole;
  lang: Lang;
  /** The interface language (Excalidraw's own menus). */
  uiLang: 'en' | 'ru';
  theme: 'light' | 'dark';
  onReady?: (handle: CanvasHandle) => void;
  onScene?: (elements: readonly SceneElement[]) => void;
  /** The scene was refused, or the guard could not hold it: the host shows the fallback. */
  onRefused?: () => void;
  /** Called once per guard update (FR-DIAGRAM-9's counter). */
  onGuard?: () => void;
}

type El = OrderedExcalidrawElement;
/** Consecutive guard updates after which the scene is given up as unholdable (fail closed). */
const MAX_GUARD_RUN = 5;

const nextFrame = () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));

export default function Canvas({ spec, role, lang, uiLang, theme, onReady, onScene, onRefused, onGuard }: CanvasProps) {
  // FR-DIAGRAM-8 (a): a refused scene never reaches the package; only its elements do.
  const built = useMemo(() => {
    const elements = toExcalidraw(spec, role, lang, convertToExcalidrawElements);
    return validateScene({ elements }).ok ? elements : null;
  }, [spec, role, lang]);
  const keep = useMemo<Protected>(() => protectedIds(spec, role), [spec, role]);
  const [api, setApi] = useState<ExcalidrawImperativeAPI | null>(null);
  const baseline = useRef<readonly El[] | null>(null);
  const updating = useRef(false);
  const guardRun = useRef(0);
  const arrows = useRef(0);
  const refused = useRef(false);

  useEffect(() => {
    if (built === null) onRefused?.();
  }, [built, onRefused]);

  // Once mounted: wait for the fonts, convert again so labels are measured with Excalifont, take the baseline.
  useEffect(() => {
    if (api === null) return;
    let live = true;
    void (async () => {
      await nextFrame();
      await document.fonts.ready;
      if (!live) return;
      const measured = toExcalidraw(spec, role, lang, convertToExcalidrawElements);
      if (!validateScene({ elements: measured }).ok) return;
      const ids = new Set(measured.map((e) => e.id));
      const current = api.getSceneElements();
      const learner = current.filter((e) => !ids.has(e.id));
      updating.current = true;
      api.updateScene({ elements: [...measured, ...learner] });
      updating.current = false;
      baseline.current = api.getSceneElements();
      api.scrollToContent(undefined, { fitToContent: true, animate: false });
      onReady?.({
        elements: () => api.getSceneElements(),
        addPair: ([from, to]) => {
          const els = api.getSceneElements();
          const a = els.find((e) => e.id === elementId(spec, from) && !e.isDeleted);
          const b = els.find((e) => e.id === elementId(spec, to) && !e.isDeleted);
          if (a === undefined || b === undefined || from === to) return;
          arrows.current += 1;
          const [arrow] = convertToExcalidrawElements([pairArrowSkeleton(a, b, freshArrowId(spec, arrows.current))], {
            regenerateIds: false,
          });
          if (arrow === undefined) return;
          updating.current = true;
          api.updateScene({ elements: bindPair(els, arrow, a.id, b.id) });
          updating.current = false;
          baseline.current = api.getSceneElements();
          onScene?.(api.getSceneElements());
        },
        removePair: (pair, exclude) => {
          updating.current = true;
          api.updateScene({ elements: removePair(api.getSceneElements(), spec, pair, exclude) });
          updating.current = false;
          baseline.current = api.getSceneElements();
          onScene?.(api.getSceneElements());
        },
      });
      onScene?.(api.getSceneElements());
    })();
    return () => {
      live = false;
    };
  }, [api, spec, role, lang, onReady, onScene]);

  const onChange = (elements: readonly El[]) => {
    if (api === null || baseline.current === null || updating.current || refused.current) return;
    const g = guard(elements, baseline.current, keep);
    if (!g.changed) {
      guardRun.current = 0;
      onScene?.(elements);
      return;
    }
    guardRun.current += 1;
    if (guardRun.current > MAX_GUARD_RUN) {
      refused.current = true;
      onRefused?.();
      return;
    }
    updating.current = true;
    api.updateScene({ elements: g.elements });
    updating.current = false;
    onGuard?.();
    onScene?.(api.getSceneElements());
  };

  if (built === null) return null;
  return (
    <Excalidraw
      excalidrawAPI={setApi}
      initialData={{ elements: built, scrollToContent: true }}
      viewModeEnabled={role === 'worked'}
      zenModeEnabled={false}
      gridModeEnabled={false}
      theme={theme}
      langCode={uiLang === 'ru' ? 'ru-RU' : 'en'}
      aiEnabled={false}
      validateEmbeddable={false}
      handleKeyboardGlobally={false}
      detectScroll={false}
      onChange={onChange}
      onPaste={() => false}
      onLinkOpen={(_element, event) => event.preventDefault()}
      UIOptions={{
        canvasActions: {
          export: false,
          loadScene: false,
          saveToActiveFile: false,
          saveAsImage: false,
          clearCanvas: false,
          changeViewBackgroundColor: false,
          toggleTheme: false,
        },
        tools: { image: false },
      }}
    >
      <MainMenu />
    </Excalidraw>
  );
}

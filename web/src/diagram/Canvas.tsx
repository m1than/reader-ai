// WEB-DIAGRAM FR-DIAGRAM-1: the one shipped module that imports the package's runtime, loaded only through
// React.lazy (DiagramView, GraphAnswer). It builds the scene from a validated spec (FR-DIAGRAM-5), refuses a scene
// validateScene refuses (FR-DIAGRAM-7, FR-DIAGRAM-8 (a)), mounts Excalidraw with every egress UI off (FR-DIAGRAM-10),
// re-measures the labels once the fonts are ready, and runs the in-session guard on every change (FR-DIAGRAM-9).
import { CaptureUpdateAction, Excalidraw, MainMenu, convertToExcalidrawElements } from '@excalidraw/excalidraw';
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
  /** The client (viewport) coordinates of an element's centre now, or null (hosts and the [browser] tests point at nodes). */
  centre(elementId: string): { x: number; y: number } | null;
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
type Capture = 'NEVER' | 'IMMEDIATELY';
/** Consecutive guard updates after which the scene is given up as unholdable (fail closed). */
const MAX_GUARD_RUN = 5;

/** A deep copy: the package mutates element objects in place (a drag), which must never move the guard's baseline. */
const snapshot = <T,>(elements: readonly T[]): T[] => structuredClone([...elements]);

/** A scene's identity for change detection: every element's id, version and nonce. */
const sceneVersion = (elements: readonly SceneElement[]): string =>
  elements.map((e) => `${e.id}:${e.version ?? 0}:${e.versionNonce ?? 0}:${e.isDeleted === true ? 1 : 0}`).join('|');

const nextFrame = () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));

export default function Canvas(props: CanvasProps) {
  const { spec, role, lang, uiLang, theme } = props;
  // The host's callbacks through a ref: a new callback identity never re-runs the mount effect (no second re-measure).
  const host = useRef(props);
  host.current = props;
  const onReady = (h: CanvasHandle) => host.current.onReady?.(h);
  // A copy of the array and of each element: the package mutates both in place (a binding written after pointer up),
  // so a host's state would otherwise see the same reference and never update.
  const onScene = (els: readonly SceneElement[]) => host.current.onScene?.(els.map((e) => ({ ...e })));
  const onRefused = () => host.current.onRefused?.();
  const onGuard = () => host.current.onGuard?.();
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
  const wrapper = useRef<HTMLDivElement>(null);
  const lastVersion = useRef('');

  useEffect(() => {
    if (built === null) host.current.onRefused?.();
  }, [built]);

  /** Fail closed: the scene is given up and the host shows the fallback and withdraws its controls. */
  const giveUp = () => {
    if (refused.current) return;
    refused.current = true;
    onRefused();
  };
  /** FR-DIAGRAM-8 (a): every scene handed to the package passes validateScene first; a refused one is given up. */
  const commit = (to: ExcalidrawImperativeAPI, elements: readonly SceneElement[], capture: Capture): boolean => {
    if (refused.current) return false;
    if (!validateScene({ elements }).ok) {
      giveUp();
      return false;
    }
    updating.current = true;
    to.updateScene({ elements: elements as El[], captureUpdate: CaptureUpdateAction[capture] });
    updating.current = false;
    return true;
  };
  /** FR-DIAGRAM-8 (a), (e): the host hears only of an accepted scene; its pairs and counts are read from it. */
  const report = (elements: readonly SceneElement[]) => {
    if (refused.current) return;
    if (!validateScene({ elements }).ok) giveUp();
    else onScene(elements);
  };

  // Once mounted: wait for the fonts, convert again so labels are measured with Excalifont, take the baseline.
  useEffect(() => {
    if (api === null) return;
    let live = true;
    void (async () => {
      await nextFrame();
      await document.fonts.ready;
      if (!live) return;
      const measured = toExcalidraw(spec, role, lang, convertToExcalidrawElements);
      // The built elements are replaced, their bound labels too (a converted label gets a fresh id each time).
      const ids = new Set([...measured, ...(built ?? [])].map((e) => e.id));
      const current = api.getSceneElements();
      const learner = current.filter((e) => !ids.has(e.id) && !(e.type === 'text' && e.containerId != null && ids.has(e.containerId)));
      if (!commit(api, [...measured, ...learner], 'NEVER')) return;
      baseline.current = snapshot(api.getSceneElements());
      api.scrollToContent(undefined, { fitToContent: true, animate: false });
      onReady?.({
        elements: () => api.getSceneElements(),
        centre: (id) => {
          // The package keeps the container's page offsets for pointer input; bring them up to date first.
          api.refresh();
          const e = api.getSceneElements().find((x) => x.id === id && !x.isDeleted);
          const rect = wrapper.current?.getBoundingClientRect();
          if (e === undefined || rect === undefined) return null;
          const { scrollX, scrollY, zoom } = api.getAppState();
          return { x: rect.left + (e.x + e.width / 2 + scrollX) * zoom.value, y: rect.top + (e.y + e.height / 2 + scrollY) * zoom.value };
        },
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
          // Undoable, as a drawn arrow is.
          if (!commit(api, bindPair(els, arrow, a.id, b.id), 'IMMEDIATELY')) return;
          baseline.current = snapshot(api.getSceneElements());
          report(api.getSceneElements());
        },
        removePair: (pair, exclude) => {
          if (!commit(api, removePair(api.getSceneElements(), spec, pair, exclude), 'IMMEDIATELY')) return;
          baseline.current = snapshot(api.getSceneElements());
          report(api.getSceneElements());
        },
      });
      report(api.getSceneElements());
    })();
    return () => {
      live = false;
    };
  }, [api, spec, role, lang]); // the callbacks are read through `host`

  const onChange = (elements: readonly El[]) => {
    if (api === null || baseline.current === null || updating.current || refused.current) return;
    // The package calls onChange on every update of its component (a re-render of the host included): only a new
    // scene is guarded and reported, so reporting it (a host state update) cannot loop.
    const version = sceneVersion(elements);
    if (version === lastVersion.current) return;
    lastVersion.current = version;
    const g = guard(elements, baseline.current, keep);
    if (!g.changed) {
      guardRun.current = 0;
      report(elements);
      return;
    }
    guardRun.current += 1;
    if (guardRun.current > MAX_GUARD_RUN) {
      giveUp();
      return;
    }
    // Never captured: undo cannot replay what the guard refused.
    if (!commit(api, g.elements, 'NEVER')) return;
    onGuard();
    // The correction must hold in the package's own scene; if it does not, the scene is given up.
    if (guard(api.getSceneElements(), baseline.current, keep).changed) {
      giveUp();
      return;
    }
    report(api.getSceneElements());
  };

  if (built === null) return null;
  return (
    <div ref={wrapper} className="diagram-mount">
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
    </div>
  );
}

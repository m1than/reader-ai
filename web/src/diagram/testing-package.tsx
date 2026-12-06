// WEB-DIAGRAM test support: a stand-in for the package's React component (vi.mock('@excalidraw/excalidraw') with the
// real converter kept), so Canvas.tsx's own logic — the props it passes, the re-measure, the guard on onChange — runs
// in jsdom against a recorded API.
import './testing';
import { useEffect } from 'react';
import type { SceneElement } from './scene';

export interface StubApi {
  scene: SceneElement[];
  updates: SceneElement[][];
  scrolls: number;
  getSceneElements: () => SceneElement[];
  updateScene: (d: { elements?: readonly SceneElement[] }) => void;
  scrollToContent: () => void;
  refresh: () => void;
  getAppState: () => { scrollX: number; scrollY: number; zoom: { value: number } };
}
export const stub: { props: Record<string, unknown> | null; api: StubApi | null; renders: number; ignoreUpdates: boolean } = {
  props: null, api: null, renders: 0, ignoreUpdates: false,
};

/** As the package does: an update is followed, after it returns, by an onChange with the new scene. */
export const makeApi = (initial: readonly SceneElement[]): StubApi => {
  const api: StubApi = {
    scene: [...initial],
    updates: [],
    scrolls: 0,
    getSceneElements: () => api.scene,
    updateScene: ({ elements }) => {
      if (elements === undefined) return;
      api.updates.push([...elements]);
      if (!stub.ignoreUpdates) api.scene = [...elements];
      queueMicrotask(() => (stub.props?.onChange as ((els: readonly SceneElement[]) => void) | undefined)?.(api.scene));
    },
    scrollToContent: () => {
      api.scrolls += 1;
    },
    refresh: () => undefined,
    getAppState: () => ({ scrollX: 0, scrollY: 0, zoom: { value: 1 } }),
  };
  return api;
};

export function Excalidraw(props: Record<string, unknown>) {
  stub.props = props;
  stub.renders += 1;
  useEffect(() => {
    const initial = (props.initialData as { elements: SceneElement[] }).elements;
    stub.api = makeApi(initial);
    (props.excalidrawAPI as (a: StubApi) => void)(stub.api);
  }, []);
  return <div data-testid="excalidraw-stub" />;
}
export function MainMenu() {
  return null;
}

/** Calls the component's onChange as the package would. */
export const change = (elements: readonly SceneElement[]) =>
  (stub.props?.onChange as (els: readonly SceneElement[], appState: unknown, files: unknown) => void)(elements, {}, {});

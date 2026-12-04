// Spike excalidraw-csp: the lazily loaded canvas module. The integration under test (README "Integration under
// test") is declared here: view mode for worked diagrams, edit mode for draw and completion, every network-facing
// action off, embeds refused, image tool hidden, our own main menu, harness.css hiding the remaining entry points.
import {
  Excalidraw,
  MainMenu,
  WelcomeScreen,
  convertToExcalidrawElements,
  exportToBlob,
  exportToSvg,
  sceneCoordsToViewportCoords,
} from '@excalidraw/excalidraw';
import '@excalidraw/excalidraw/index.css';
import type { ExcalidrawImperativeAPI } from '@excalidraw/excalidraw/types';
import './harness.css';
import specsFile from '../fixtures/specs.json';
import hostile from '../fixtures/hostile-scene.json';
import { type DiagramSpec, type SceneElement, fromScene, toExcalidraw, validate } from './diagram';

interface Scenario {
  spec?: string;
  hostile?: true;
  view: boolean;
  lang: 'en' | 'ru-RU';
}

// Declared as data: run.mts drives the same names.
const SCENARIOS: Record<string, Scenario> = {
  'view-worked': { spec: 'worked-en', view: true, lang: 'en' },
  'view-max-ru': { spec: 'max-ru', view: true, lang: 'ru-RU' },
  'edit-draw': { spec: 'draw-en', view: false, lang: 'en' },
  'edit-completion-ru': { spec: 'completion-ru', view: false, lang: 'ru-RU' },
  'export-png': { spec: 'worked-en', view: true, lang: 'en' },
  'export-svg': { spec: 'worked-en', view: true, lang: 'en' },
  'export-svg-nofonts': { spec: 'worked-en', view: true, lang: 'en' },
  'hostile-raw': { hostile: true, view: false, lang: 'en' },
};

const specs = specsFile as unknown as Record<string, unknown>;

const initialElements = (s: Scenario): ReturnType<typeof convertToExcalidrawElements> => {
  // The hostile scene is loaded raw on purpose (validator bypassed) to observe the CSP as the second line.
  if (s.hostile) return hostile.elements as unknown as ReturnType<typeof convertToExcalidrawElements>;
  const checked = validate(specs[s.spec as string]);
  if (!checked.ok) throw new Error(`fixture ${s.spec}: ${checked.errors.join('; ')}`);
  return toExcalidraw(checked.value as DiagramSpec, convertToExcalidrawElements);
};

declare global {
  interface Window {
    __harness?: Record<string, unknown>;
  }
}

export default function Canvas({ scenario }: { scenario: string }) {
  const s = SCENARIOS[scenario];
  if (s === undefined) return <p>Unknown scenario {scenario}</p>;
  const elements = initialElements(s);
  const onApi = (api: ExcalidrawImperativeAPI) => {
    const scene = () => ({ elements: api.getSceneElements(), appState: api.getAppState(), files: api.getFiles() });
    window.__harness = {
      scenario,
      expected: elements.length,
      count: () => api.getSceneElements().length,
      graph: () => fromScene(api.getSceneElements() as unknown as SceneElement[]),
      // Scene coordinates to viewport (client) coordinates, for the pointer.
      toViewport: (x: number, y: number) => sceneCoordsToViewportCoords({ sceneX: x, sceneY: y }, api.getAppState()),
      element: (id: string) => api.getSceneElements().find((e) => e.id === id),
      elements: () => api.getSceneElements().map((e) => ({ id: e.id, type: e.type, link: e.link })),
      exportPng: async () => (await exportToBlob({ ...scene(), mimeType: 'image/png' })).size,
      exportSvg: async (skipInliningFonts: boolean) =>
        (await exportToSvg({ ...scene(), skipInliningFonts })).outerHTML.length,
    };
  };
  return (
    <div className="canvas">
      <Excalidraw
        excalidrawAPI={onApi}
        initialData={{
          elements,
          files: s.hostile ? (hostile.files as never) : undefined,
          appState: { viewBackgroundColor: '#ffffff' },
          scrollToContent: true,
        }}
        viewModeEnabled={s.view}
        langCode={s.lang}
        aiEnabled={false}
        validateEmbeddable={false}
        UIOptions={{
          canvasActions: {
            export: false,
            loadScene: false,
            saveToActiveFile: false,
            saveAsImage: false,
            changeViewBackgroundColor: false,
            toggleTheme: false,
            clearCanvas: true,
          },
          tools: { image: false },
        }}
      >
        <MainMenu>
          <MainMenu.DefaultItems.ClearCanvas />
        </MainMenu>
        <WelcomeScreen>
          <WelcomeScreen.Hints.ToolbarHint />
        </WelcomeScreen>
      </Excalidraw>
    </div>
  );
}

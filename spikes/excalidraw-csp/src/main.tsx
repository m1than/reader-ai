// Spike excalidraw-csp harness entry: a minimal page that lazy-loads the canvas module (as a lesson route would),
// so the build's dynamic chunk is the cost a lesson with a diagram pays. The scenario comes from `?scenario=`.
import { StrictMode, Suspense, lazy } from 'react';
import { createRoot } from 'react-dom/client';

// Self-hosted fonts (run.mts serves the package's dist/prod/fonts here). Set before the Excalidraw module loads.
(window as unknown as { EXCALIDRAW_ASSET_PATH: string }).EXCALIDRAW_ASSET_PATH = '/excalidraw-assets/';

const Canvas = lazy(() => import('./Canvas'));
const scenario = new URLSearchParams(window.location.search).get('scenario') ?? 'view-worked';

createRoot(document.getElementById('root') as HTMLElement).render(
  <StrictMode>
    <Suspense fallback={<p>Loading the diagram…</p>}>
      <Canvas scenario={scenario} />
    </Suspense>
  </StrictMode>,
);

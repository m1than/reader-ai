// Spike excalidraw-csp, positive control: a worker request to another origin (connect-src 'self' blocks it).
fetch('https://example.invalid/control-worker').then(
  () => postMessage('fetched'),
  () => postMessage('blocked'),
);

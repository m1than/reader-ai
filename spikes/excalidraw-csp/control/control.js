// Spike excalidraw-csp, positive control (no Excalidraw): proves each capture path of run.mts fires under the same
// CSP and headers. Each line below is a known violation or a known request to another origin.
// 1. A style attribute (style-src-attr): a document event, an endpoint report, a console message.
const styled = document.createElement('div');
styled.id = 'styled';
styled.textContent = 'styled';
document.body.append(styled);
styled.setAttribute('style', 'color: red');

// 2. A data: cursor set through CSSOM, as Excalidraw sets its eraser cursor (img-src has no data:). Reported only:
//    whether headless Chromium fetches cursor images at all.
const cursor = document.createElement('div');
cursor.id = 'cursor';
cursor.textContent = 'cursor';
cursor.className = 'cursor-box';
document.body.append(cursor);
cursor.style.cursor =
  'url(data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==) 0 0, auto';

// 3. An image from another origin (img-src).
const img = new Image();
img.alt = '';
img.src = 'https://example.invalid/control.png';
document.body.append(img);

// 4. A same-origin worker that fetches another origin (connect-src inside the worker: only the endpoint sees it).
const worker = new Worker('/control/worker.js', { type: 'module' });
worker.onmessage = (e) => {
  document.body.dataset.worker = String(e.data);
};

// 5. A navigation to another origin in a new window (not a CSP matter): the context route must abort and count it.
document.getElementById('open').addEventListener('click', () => {
  window.open('http://example.invalid/control', '_blank');
});
document.body.dataset.ready = '1';

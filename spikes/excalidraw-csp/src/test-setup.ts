// jsdom has no canvas. @excalidraw/excalidraw probes a 2D context at import time (`'filter' in ctx`) and measures
// text through one; a fixed stub (8 px per character) keeps the conversion deterministic in the unit tests.
const stub = {
  filter: 'none',
  font: '',
  measureText: (t: string) => ({ width: [...t].length * 8, actualBoundingBoxAscent: 10, actualBoundingBoxDescent: 3 }),
};
HTMLCanvasElement.prototype.getContext = (() => stub) as unknown as typeof HTMLCanvasElement.prototype.getContext;

// No FontFace or document.fonts in jsdom: the converter registers fonts to read their line heights; nothing loads.
class StubFontFace {
  family: string;
  status = 'loaded';
  constructor(family: string) {
    this.family = family;
  }
  load(): Promise<this> {
    return Promise.resolve(this);
  }
}
(globalThis as unknown as { FontFace: unknown }).FontFace = StubFontFace;
Object.defineProperty(document, 'fonts', {
  value: { add: () => undefined, has: () => false, check: () => true, load: () => Promise.resolve([]), [Symbol.iterator]: [][Symbol.iterator] },
});

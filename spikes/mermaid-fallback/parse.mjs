// Parse Mermaid fallback blocks (SRV-LESSON FR-LESSON-36) with Mermaid itself, no rendering: node labels, edges,
// arrow kinds. Usage: npm install && node parse.mjs cases.json
import { JSDOM } from 'jsdom';
import { readFileSync } from 'node:fs';

const dom = new JSDOM('<!doctype html><html><body></body></html>');
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.DOMParser = dom.window.DOMParser;
globalThis.Element = dom.window.Element;
globalThis.HTMLElement = dom.window.HTMLElement;
const mermaid = (await import('mermaid')).default;
mermaid.initialize({ startOnLoad: false, securityLevel: 'strict' });

const cases = JSON.parse(readFileSync(process.argv[2], 'utf8'));
for (const { name, text } of cases) {
  try {
    await mermaid.parse(text);
    const { db } = await mermaid.mermaidAPI.getDiagramFromText(text);
    const vertices = [...db.getVertices().values()].map((v) => v.text);
    const edges = db.getEdges().map((e) => [e.start, e.end, e.type, e.text]);
    console.log(JSON.stringify({ name, ok: true, vertices, edges }));
  } catch (error) {
    console.log(JSON.stringify({ name, ok: false, error: String(error?.message ?? error).slice(0, 300) }));
  }
}

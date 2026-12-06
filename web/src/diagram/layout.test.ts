// @trace FR-DIAGRAM-5
// Layout and conversion with the package's converter (jsdom, stub canvas): determinism, arrows border to border with
// one end arrowhead, filled boxes, composite ids, provenance, labels, locks per role.
import './testing';
import { convertToExcalidrawElements } from '@excalidraw/excalidraw';
import { describe, expect, it } from 'vitest';
import { CANVAS_FONT_FAMILY, ROUGHNESS } from './bounds';
import { type CanvasRole, BOX, layout, toExcalidraw, toSkeleton } from './spec';
import { LESSON, spec } from './testing';

const convert = convertToExcalidrawElements;
const roles: CanvasRole[] = ['worked', 'completion', 'draw'];

describe('layout', () => {
  it('is deterministic and left to right along directed edges', () => {
    const s = spec('worked-en');
    expect([...layout(s).entries()]).toEqual([...layout(structuredClone(s)).entries()]);
    const p = layout(s);
    for (const e of s.edges.filter((x) => x.rel !== 'contrasts'))
      expect((p.get(e.to)?.x ?? 0) > (p.get(e.from)?.x ?? 0), `${e.from} → ${e.to}`).toBe(true);
  });

  it('lays out a cycle (river → sea closes one)', () => {
    const p = layout(spec('completion-ru'));
    expect(p.size).toBe(4);
  });

  it('never overlaps two boxes', () => {
    for (const d of LESSON.metadata.reader.diagrams) {
      const boxes = [...layout(d).values()];
      for (let i = 0; i < boxes.length; i += 1)
        for (let j = i + 1; j < boxes.length; j += 1) {
          const a = boxes[i]!;
          const b = boxes[j]!;
          const apart = Math.abs(a.x - b.x) >= BOX.w || Math.abs(a.y - b.y) >= BOX.h;
          expect(apart, `${d.id} ${i} ${j}`).toBe(true);
        }
    }
  });
});

describe('toExcalidraw', () => {
  it('keeps the composite ids and writes provenance on every element', () => {
    const s = spec('worked-en');
    const els = toExcalidraw(s, 'worked', 'en', convert);
    for (const n of s.nodes) {
      const box = els.find((e) => e.id === `${s.id}/${n.id}`);
      expect(box?.type).toBe('rectangle');
      expect(box?.customData).toMatchObject({ diagram: s.id, node: n.id });
      expect(box?.backgroundColor).toBe('#ffffff');
      expect(box?.fillStyle).toBe('solid');
      expect(box?.roughness).toBe(ROUGHNESS);
    }
    for (const e of s.edges) {
      const arrow = els.find((x) => x.id === `${s.id}/${e.id}`);
      expect(arrow?.type).toBe('arrow');
      expect(arrow?.customData).toMatchObject({ diagram: s.id, edge: e.id, cite: e.cite });
    }
  });

  it('runs arrows from border to border with one end arrowhead, bound to both nodes', () => {
    const s = spec('worked-en');
    const els = toExcalidraw(s, 'worked', 'en', convert);
    for (const e of s.edges) {
      const a = els.find((x) => x.id === `${s.id}/${e.id}`) as unknown as {
        x: number; y: number; points: [number, number][]; startArrowhead: unknown; endArrowhead: unknown;
        startBinding: { elementId: string } | null; endBinding: { elementId: string } | null;
      };
      expect(a.startArrowhead).toBeNull();
      expect(a.endArrowhead).toBe('arrow');
      expect(a.startBinding?.elementId).toBe(`${s.id}/${e.from}`);
      expect(a.endBinding?.elementId).toBe(`${s.id}/${e.to}`);
      const from = els.find((x) => x.id === `${s.id}/${e.from}`)!;
      const start = { x: a.x, y: a.y };
      const inside = start.x > from.x && start.x < from.x + from.width && start.y > from.y && start.y < from.y + from.height;
      expect(inside, `${e.id} starts outside its box`).toBe(false);
    }
  });

  it("labels an arrow with its label, else the rel word in the course language; text in the canvas's family", () => {
    const s = spec('completion-ru');
    const els = toExcalidraw(s, 'worked', 'ru', convert);
    const label = (id: string) => els.find((x) => x.type === 'text' && x.containerId === `${s.id}/${id}`) as { text: string; fontFamily: number } | undefined;
    expect(label('e1')?.text).toBe('испарение');
    expect(label('e2')?.text).toBe('вызывает');
    for (const t of els.filter((x) => x.type === 'text')) expect((t as { fontFamily: number }).fontFamily).toBe(CANVAS_FONT_FAMILY);
  });

  it('writes "?" on a blank node in completion and leaves its blank edge out', () => {
    const s = spec('completion-ru');
    const els = toExcalidraw(s, 'completion', 'ru', convert);
    const rain = els.find((x) => x.type === 'text' && x.containerId === `${s.id}/rain`) as { text: string } | undefined;
    expect(rain?.text).toBe('?');
    expect(els.some((x) => x.id === `${s.id}/e3`)).toBe(false);
  });

  it('locks every element in worked, only the shown edges otherwise', () => {
    const s = spec('completion-ru');
    for (const role of roles) {
      const sk = toSkeleton(s, role, 'ru');
      for (const k of sk) {
        const locked = (k as { locked?: boolean }).locked;
        if (k.type === 'arrow') expect(locked, `${role} arrow`).toBe(true);
        else expect(locked, `${role} node`).toBe(role === 'worked');
      }
    }
  });
});

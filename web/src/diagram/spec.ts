// WEB-DIAGRAM FR-DIAGRAM-5: `diagram/v1` by code (ADR-0047 Decision 2). Pure functions: validate an untrusted spec,
// lay it out, convert it to Excalidraw skeletons with composite element ids, and write its text equivalent. The model
// never draws; the converter is injected (`toExcalidraw`'s `convert`), so this module imports only types from the
// package and runs anywhere.
import type { ExcalidrawElementSkeleton } from '@excalidraw/excalidraw/data/transform';
import { BOUNDS, CANVAS_FONT_FAMILY, ROUGHNESS } from './bounds';

export const RELS = ['causes', 'part_of', 'produces', 'flows_to', 'contrasts'] as const;
export type Rel = (typeof RELS)[number];
/** ADR-0047 Decision 5's roles. */
export const ROLES = ['worked', 'completion', 'draw', 'none'] as const;
export type Role = (typeof ROLES)[number];
/** The roles a canvas is built for (`none` shows the worked view when opened). */
export type CanvasRole = 'worked' | 'completion' | 'draw';
/** The course language of the labels and the text equivalent. */
export type Lang = 'en' | 'ru';

export interface DiagramNode {
  id: string;
  label: string;
  concept?: string;
  cite?: string;
}
export interface DiagramEdge {
  id: string;
  from: string;
  to: string;
  rel: Rel;
  label?: string;
  cite: string;
}
export interface DiagramSpec {
  id: string;
  concept?: string;
  nodes: DiagramNode[];
  edges: DiagramEdge[];
  blank?: string[];
}
export type Pair = readonly [string, string];

export type Result<T> = { ok: true; value: T } | { ok: false; code: string; errors: string[] };

const LOCAL_ID = /^[a-z][a-z0-9_-]{0,31}$/;
const DIAGRAM_ID = /^dia:[a-z0-9][a-z0-9_.-]*$/;
// SRV-LESSON's concept id (cell.schema.json).
const CONCEPT = /^con:[a-z0-9]+(-[a-z0-9]+)*$/;
// The `spn:` form of SRV-LESSON's span reference (cell.schema.json).
const CITE = /^spn:[0-9a-f]{64}:p[1-9][0-9]{0,4}:(0|[1-9][0-9]{0,9})-(0|[1-9][0-9]{0,9})(#(0|[1-9][0-9]{0,5}))?$/;
// FR-DIAGRAM-5's refused code points, the set SRV-LESSON's schema refuses: control (line breaks included), line and
// paragraph separators, zero-width, bidi. Built from code points so the source holds no invisible character.
export const REFUSED_RANGES: readonly (readonly [number, number])[] = [
  [0x0000, 0x001f], [0x007f, 0x009f], [0x2028, 0x2029], [0x200b, 0x200d], [0x2060, 0x2060], [0xfeff, 0xfeff],
  [0x061c, 0x061c], [0x200e, 0x200f], [0x202a, 0x202e], [0x2066, 0x2069],
];
const REFUSED = new RegExp(
  `[${REFUSED_RANGES.map(([a, b]) => `\\u{${a.toString(16)}}-\\u{${b.toString(16)}}`).join('')}]`,
  'u',
);

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);

const onlyKeys = (o: Record<string, unknown>, allowed: readonly string[], where: string, errors: string[]): void => {
  for (const k of Object.keys(o)) if (!allowed.includes(k)) errors.push(`${where}: unknown field "${k}"`);
};

const label = (v: unknown, max: number, where: string, errors: string[]): void => {
  if (typeof v !== 'string' || v.trim() === '') return void errors.push(`${where}: must be a non-empty string`);
  if ([...v].length > max) errors.push(`${where}: longer than ${max} characters`);
  if (REFUSED.test(v)) errors.push(`${where}: control, separator, zero-width or bidi character`);
  if (v.includes('`')) errors.push(`${where}: backtick`);
  if (v.includes('%%')) errors.push(`${where}: %% (Mermaid's comment marker)`);
};

const ref = (v: unknown, re: RegExp, where: string, errors: string[], required = false): void => {
  if (v === undefined && !required) return;
  if (typeof v !== 'string' || !re.test(v)) errors.push(`${where}: malformed or missing`);
};

/** Validates an untrusted value as `diagram/v1`; every reason is reported, code `spec_invalid`. */
export const validate = (input: unknown): Result<DiagramSpec> => {
  const errors: string[] = [];
  if (!isObject(input)) return { ok: false, code: 'spec_invalid', errors: ['diagram: must be an object'] };
  onlyKeys(input, ['id', 'concept', 'nodes', 'edges', 'blank'], 'diagram', errors);
  if (typeof input.id !== 'string' || !DIAGRAM_ID.test(input.id) || input.id.length > BOUNDS.diagram_id_chars)
    errors.push(`diagram.id: must be dia:<slug>, at most ${BOUNDS.diagram_id_chars} characters`);
  ref(input.concept, CONCEPT, 'diagram.concept', errors);
  const nodes: unknown[] = Array.isArray(input.nodes) ? input.nodes : [];
  const edges: unknown[] = Array.isArray(input.edges) ? input.edges : [];
  if (!Array.isArray(input.nodes)) errors.push('diagram.nodes: must be an array');
  if (!Array.isArray(input.edges)) errors.push('diagram.edges: must be an array');
  if (nodes.length < BOUNDS.nodes.min) errors.push(`diagram.nodes: at least ${BOUNDS.nodes.min}`);
  if (nodes.length > BOUNDS.nodes.max) errors.push(`diagram.nodes: more than ${BOUNDS.nodes.max}`);
  if (edges.length < BOUNDS.edges.min) errors.push(`diagram.edges: at least ${BOUNDS.edges.min}`);
  if (edges.length > BOUNDS.edges.max) errors.push(`diagram.edges: more than ${BOUNDS.edges.max}`);

  const ids = new Set<string>();
  const nodeIds = new Set<string>();
  const claim = (id: unknown, where: string): void => {
    if (typeof id !== 'string' || !LOCAL_ID.test(id)) errors.push(`${where}.id: must match ${LOCAL_ID.source}`);
    else if (ids.has(id)) errors.push(`${where}.id: duplicate "${id}"`);
    else ids.add(id);
  };
  nodes.forEach((n, i) => {
    const where = `diagram.nodes[${i}]`;
    if (!isObject(n)) return void errors.push(`${where}: must be an object`);
    onlyKeys(n, ['id', 'label', 'concept', 'cite'], where, errors);
    claim(n.id, where);
    if (typeof n.id === 'string') nodeIds.add(n.id);
    label(n.label, BOUNDS.node_label_chars, `${where}.label`, errors);
    ref(n.concept, CONCEPT, `${where}.concept`, errors);
    ref(n.cite, CITE, `${where}.cite`, errors);
  });
  const triples = new Set<string>();
  const contrasts = new Set<string>();
  edges.forEach((e, i) => {
    const where = `diagram.edges[${i}]`;
    if (!isObject(e)) return void errors.push(`${where}: must be an object`);
    onlyKeys(e, ['id', 'from', 'to', 'rel', 'label', 'cite'], where, errors);
    claim(e.id, where);
    if (!RELS.includes(e.rel as Rel)) errors.push(`${where}.rel: must be one of ${RELS.join(', ')}`);
    if (e.label !== undefined) label(e.label, BOUNDS.edge_label_chars, `${where}.label`, errors);
    ref(e.cite, CITE, `${where}.cite`, errors, true);
    for (const end of ['from', 'to'] as const)
      if (typeof e[end] !== 'string' || !nodeIds.has(e[end])) errors.push(`${where}.${end}: names no node`);
    if (e.from === e.to) errors.push(`${where}: self edge`);
    const t = `${String(e.from)}|${String(e.to)}|${String(e.rel)}`;
    if (triples.has(t)) errors.push(`${where}: duplicate edge ${t}`);
    triples.add(t);
    if (e.rel === 'contrasts') {
      const u = [String(e.from), String(e.to)].sort().join('|');
      if (contrasts.has(u)) errors.push(`${where}: duplicate contrasts edge between ${u}`);
      contrasts.add(u);
    }
  });
  if (input.blank !== undefined) {
    if (!Array.isArray(input.blank)) errors.push('diagram.blank: must be an array');
    else {
      for (const b of input.blank as unknown[])
        if (typeof b !== 'string' || !ids.has(b)) errors.push(`diagram.blank: "${String(b)}" names no node or edge`);
      if (new Set(input.blank).size !== input.blank.length) errors.push('diagram.blank: duplicates');
    }
  }
  return errors.length > 0 ? { ok: false, code: 'spec_invalid', errors } : { ok: true, value: input as unknown as DiagramSpec };
};

/** ADR-0047 Decision 5: a completion role with an empty `blank` is the worked view; `none` opens the worked view. */
export const canvasRole = (spec: DiagramSpec, role: Role): CanvasRole =>
  role === 'none' ? 'worked' : role === 'completion' && (spec.blank ?? []).length === 0 ? 'worked' : role;

/** The edges a view shows: all in worked, the non-blanked ones in completion, none in draw. */
export const shownEdges = (spec: DiagramSpec, role: CanvasRole): DiagramEdge[] => {
  if (role === 'draw') return [];
  const blank = new Set(spec.blank ?? []);
  return role === 'completion' ? spec.edges.filter((e) => !blank.has(e.id)) : [...spec.edges];
};
/** The edges a view hides (Decision 6: all in draw, the blanked edges in completion). */
export const hiddenEdges = (spec: DiagramSpec, role: CanvasRole): DiagramEdge[] => {
  const shown = new Set(shownEdges(spec, role).map((e) => e.id));
  return spec.edges.filter((e) => !shown.has(e.id));
};
/** A graph item's key (ADR-0047 Decision 3): the pairs of its diagram's edges of the item's rel. */
export const graphKey = (spec: DiagramSpec, rel: Rel): Pair[] =>
  spec.edges.filter((e) => e.rel === rel).map((e) => [e.from, e.to] as const);

export const elementId = (spec: DiagramSpec, localId: string): string => `${spec.id}/${localId}`;

// ---------------------------------------------------------------------------------------------------------------
// Layout: deterministic, a function of the spec only.

export const BOX = { w: 200, h: 72, gapX: 168, gapY: 64 } as const;
export interface Point { x: number; y: number }

/** Longest-path layers over the directed edges (contrasts ignored; cycles broken by input order), left to right. */
const layers = (spec: DiagramSpec): string[][] => {
  const directed = spec.edges.filter((e) => e.rel !== 'contrasts');
  const order = new Map(spec.nodes.map((n, i) => [n.id, i]));
  // Edges that go back in input order are dropped for layering, so a cycle still lays out.
  const forward = directed.filter((e) => (order.get(e.from) ?? 0) < (order.get(e.to) ?? 0));
  const depth = new Map<string, number>(spec.nodes.map((n) => [n.id, 0]));
  for (let round = 0; round < spec.nodes.length; round += 1)
    for (const e of forward) depth.set(e.to, Math.max(depth.get(e.to) ?? 0, (depth.get(e.from) ?? 0) + 1));
  const out: string[][] = [];
  for (const n of spec.nodes) (out[depth.get(n.id) ?? 0] ??= []).push(n.id);
  for (let l = 1; l < out.length; l += 1) {
    const prev = new Map((out[l - 1] ?? []).map((id, i) => [id, i]));
    const bary = (id: string): number => {
      const ps = forward.filter((e) => e.to === id && prev.has(e.from)).map((e) => prev.get(e.from) as number);
      return ps.length === 0 ? Number.POSITIVE_INFINITY : ps.reduce((a, b) => a + b, 0) / ps.length;
    };
    const within = new Map((out[l] ?? []).map((id, i) => [id, i]));
    out[l] = [...(out[l] ?? [])].sort((a, b) => bary(a) - bary(b) || (within.get(a) ?? 0) - (within.get(b) ?? 0));
  }
  return out.filter((layer) => layer.length > 0);
};

/** Top-left corner of every node's box: one layered layout, left to right. */
export const layout = (spec: DiagramSpec): Map<string, Point> => {
  const pos = new Map<string, Point>();
  const ls = layers(spec);
  const widest = Math.max(...ls.map((l) => l.length));
  ls.forEach((layer, li) =>
    layer.forEach((id, i) => {
      pos.set(id, { x: li * (BOX.w + BOX.gapX), y: ((widest - layer.length) / 2 + i) * (BOX.h + BOX.gapY) });
    }),
  );
  return pos;
};

/** Gap between a box border and an arrow end, in scene pixels. */
export const ARROW_GAP = 6;
export interface Box { x: number; y: number; width: number; height: number }

/** The segment between two boxes along their centre line, clipped at each border plus a gap. */
export const borderSegment = (a: Box, b: Box): [Point, Point] => {
  const ca = { x: a.x + a.width / 2, y: a.y + a.height / 2 };
  const cb = { x: b.x + b.width / 2, y: b.y + b.height / 2 };
  const dx = cb.x - ca.x;
  const dy = cb.y - ca.y;
  const len = Math.hypot(dx, dy) || 1;
  const cut = (w: number, h: number) =>
    Math.min(dx === 0 ? Infinity : w / 2 / Math.abs(dx), dy === 0 ? Infinity : h / 2 / Math.abs(dy)) * len + ARROW_GAP;
  const ux = dx / len;
  const uy = dy / len;
  const r = (v: number) => Math.round(v * 100) / 100;
  const sa = cut(a.width, a.height);
  const sb = cut(b.width, b.height);
  return [
    { x: r(ca.x + ux * sa), y: r(ca.y + uy * sa) },
    { x: r(cb.x - ux * sb), y: r(cb.y - uy * sb) },
  ];
};

// ---------------------------------------------------------------------------------------------------------------
// Words in the course language (FR-DIAGRAM-16: a table keyed by lang, so toText is pure and synchronous).

export const WORDS: Record<Lang, Record<Rel, string> & { nodes: string; edges: string; none: string; blank: string }> = {
  en: {
    causes: 'causes', part_of: 'is part of', produces: 'produces', flows_to: 'flows to', contrasts: 'contrasts with',
    nodes: 'Nodes', edges: 'Connections', none: 'none', blank: '(blank)',
  },
  ru: {
    causes: 'вызывает', part_of: 'входит в', produces: 'производит', flows_to: 'переходит в',
    contrasts: 'противопоставляется', nodes: 'Узлы', edges: 'Связи', none: 'нет', blank: '(пропуск)',
  },
};
export const BLANK_LABEL = '?';

// ---------------------------------------------------------------------------------------------------------------
// Conversion to Excalidraw skeletons.

export interface Provenance {
  diagram: string;
  node?: string;
  edge?: string;
  concept?: string;
  cite?: string;
}

/** The skeletons of a valid spec for a role: one labelled box per node, one bound arrow per shown edge. */
export const toSkeleton = (spec: DiagramSpec, role: CanvasRole, lang: Lang): ExcalidrawElementSkeleton[] => {
  const pos = layout(spec);
  const blank = new Set(role === 'completion' ? spec.blank ?? [] : []);
  const common = { roughness: ROUGHNESS, strokeWidth: 1 } as const;
  // Given nodes are locked only in the worked view: 0.18.1 binds a drawn arrow only to an unlocked shape, so in the
  // other views the guard (FR-DIAGRAM-9) holds them in place instead. Shown edges are always locked.
  const nodeLocked = role === 'worked';
  const labelOf = (text: string) => ({ text, fontFamily: CANVAS_FONT_FAMILY });
  const shapes: ExcalidrawElementSkeleton[] = spec.nodes.map((n) => {
    const p = pos.get(n.id) as Point;
    const customData: Provenance = { diagram: spec.id, node: n.id };
    if (n.concept !== undefined) customData.concept = n.concept;
    if (n.cite !== undefined) customData.cite = n.cite;
    return {
      type: 'rectangle',
      id: elementId(spec, n.id),
      x: p.x,
      y: p.y,
      width: BOX.w,
      height: BOX.h,
      ...common,
      locked: nodeLocked,
      // A filled box: Excalidraw binds a drawn arrow anywhere inside a filled shape, only near the outline of a
      // transparent one (spike run 2).
      backgroundColor: '#ffffff',
      fillStyle: 'solid',
      label: labelOf(blank.has(n.id) ? BLANK_LABEL : n.label),
      customData,
    } as ExcalidrawElementSkeleton;
  });
  const arrows: ExcalidrawElementSkeleton[] = shownEdges(spec, role).map((e) => {
    const a = pos.get(e.from) as Point;
    const b = pos.get(e.to) as Point;
    const boxA = { ...a, width: BOX.w, height: BOX.h };
    const boxB = { ...b, width: BOX.w, height: BOX.h };
    // An edge to the next layer is straight. Any other (backwards, within a layer, or across layers) bends over a
    // point above both boxes, so it never runs through a box between them.
    const adjacent = b.x - a.x === BOX.w + BOX.gapX;
    const bend = adjacent ? null : { x: (a.x + b.x) / 2 + BOX.w / 2, y: Math.min(a.y, b.y) - BOX.gapY / 2 - 12, width: 0, height: 0 };
    const [start, end] = bend === null ? borderSegment(boxA, boxB) : [borderSegment(boxA, bend)[0], borderSegment(bend, boxB)[1]];
    const dx = end.x - start.x;
    const dy = end.y - start.y;
    const points: [number, number][] = bend === null ? [[0, 0], [dx, dy]] : [[0, 0], [bend.x - start.x, bend.y - start.y], [dx, dy]];
    const xs = points.map((p) => p[0]);
    const ys = points.map((p) => p[1]);
    return {
      type: 'arrow',
      id: elementId(spec, e.id),
      x: start.x,
      y: start.y,
      width: Math.max(...xs) - Math.min(...xs),
      height: Math.max(...ys) - Math.min(...ys),
      points,
      ...common,
      locked: true,
      startArrowhead: null,
      endArrowhead: 'arrow',
      start: { id: elementId(spec, e.from) },
      end: { id: elementId(spec, e.to) },
      label: labelOf(e.label ?? WORDS[lang][e.rel]),
      customData: { diagram: spec.id, edge: e.id, cite: e.cite } satisfies Provenance,
    } as ExcalidrawElementSkeleton;
  });
  return [...shapes, ...arrows];
};

/** `convert` (the package's convertToExcalidrawElements) of the skeletons with the composite ids kept. */
export type Convert<E> = (skeletons: ExcalidrawElementSkeleton[], opts: { regenerateIds: boolean }) => E;
export const toExcalidraw = <E>(spec: DiagramSpec, role: CanvasRole, lang: Lang, convert: Convert<E>): E =>
  convert(toSkeleton(spec, role, lang), { regenerateIds: false });

// ---------------------------------------------------------------------------------------------------------------
// The text equivalent.

/** What the text shows: a canvas role, or a graph item before or after its outcome. */
export type TextView = CanvasRole | 'graph-before' | 'graph-after';

/** One line per node, then one line per shown edge ("A → causes → B (label)"), hiding what the view hides. */
export const toText = (spec: DiagramSpec, view: TextView, lang: Lang): string => {
  const w = WORDS[lang];
  const blank = new Set(view === 'completion' ? spec.blank ?? [] : []);
  const name = new Map(spec.nodes.map((n) => [n.id, blank.has(n.id) ? w.blank : n.label]));
  const lines = [`${w.nodes}:`, ...spec.nodes.map((n) => `- ${name.get(n.id) ?? n.id}`)];
  if (view === 'graph-before') return lines.join('\n');
  const edges =
    view === 'graph-after' ? spec.edges : shownEdges(spec, view);
  lines.push(`${w.edges}:`);
  if (edges.length === 0) lines.push(`- ${w.none}`);
  for (const e of edges)
    lines.push(`- ${name.get(e.from) ?? e.from} → ${w[e.rel]} → ${name.get(e.to) ?? e.to}${e.label === undefined ? '' : ` (${e.label})`}`);
  return lines.join('\n');
};

/** FR-DIAGRAM-16: "Diagram: " and the first labels, "…" when there are more (blanked labels as "?"). */
export const accessibleName = (spec: DiagramSpec, role: CanvasRole, prefix: string): string => {
  const blank = new Set(role === 'completion' ? spec.blank ?? [] : []);
  const labels = spec.nodes.map((n) => (blank.has(n.id) ? BLANK_LABEL : n.label));
  const head = labels.slice(0, BOUNDS.accessible_name_labels).join(', ');
  return `${prefix}${head}${labels.length > BOUNDS.accessible_name_labels ? ', …' : ''}`;
};

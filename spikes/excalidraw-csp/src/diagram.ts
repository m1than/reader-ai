// Spike excalidraw-csp: `diagram/v1` (docs/research/visual-learning-excalidraw-2026-12.md section 5.1) as pure
// functions. Spike code: never imported by shipped code. The model would write a spec; code validates it, lays it out,
// converts it to Excalidraw skeletons, reads a scene back as a graph and renders a graph as text.
// Only type imports from Excalidraw: the conversion itself is injected (`toExcalidraw`'s `convert`), so this module
// runs anywhere and a change of the beta skeleton API touches one function.
import type { ExcalidrawElementSkeleton } from '@excalidraw/excalidraw/data/transform';

export const RELS = ['requires', 'causes', 'part_of', 'produces', 'flows_to', 'contrasts'] as const;
export const LAYOUTS = ['flow-lr', 'tree', 'layers', 'cycle', 'sequence'] as const;
export const ROLES = ['worked', 'completion', 'draw'] as const;
export type Rel = (typeof RELS)[number];
export type Layout = (typeof LAYOUTS)[number];
export type Role = (typeof ROLES)[number];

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
  cite?: string;
}
export interface DiagramSpec {
  id: string;
  layout: Layout;
  role: Role;
  nodes: DiagramNode[];
  edges: DiagramEdge[];
  blank?: string[];
}

/** Caps from the research note (section 3, coherence): *chosen*, a hypothesis, not a measurement. */
export const LIMITS = {
  nodes: 12,
  edges: 16,
  nodeLabel: 60,
  edgeLabel: 40,
  // Scene validator caps (*chosen* for the spike): far above a 12-node diagram (about 60 elements with labels and
  // arrows) and far below anything that slows a canvas.
  sceneElements: 500,
  sceneBytes: 512 * 1024,
} as const;

const ID = /^[a-z][a-z0-9_-]{0,31}$/;
const DIAGRAM_ID = /^dia:[a-z0-9][a-z0-9_.-]{0,63}$/;
const CONCEPT = /^con:[a-z0-9][a-z0-9_.-]{0,63}$/;
const CITE = /^spn:[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/;
// A label is one line of plain text: no C0/C1 controls, zero-width or direction marks (U+200B–U+200F), line or
// paragraph separators and bidi embeddings or overrides (U+2028–U+202E), word joiner and bidi isolates
// (U+2060–U+2069), BOM. Built from code points so the source holds no invisible characters.
const CONTROL_RANGES: readonly (readonly [number, number])[] = [
  [0x00, 0x1f], [0x7f, 0x9f], [0x200b, 0x200f], [0x2028, 0x202e], [0x2060, 0x2069], [0xfeff, 0xfeff],
];
const CONTROL = new RegExp(`[${CONTROL_RANGES.map(([a, b]) => `${String.fromCodePoint(a)}-${String.fromCodePoint(b)}`).join('')}]`, 'u');

export type Result<T> = { ok: true; value: T } | { ok: false; errors: string[] };

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);

const onlyKeys = (o: Record<string, unknown>, allowed: readonly string[], where: string, errors: string[]): void => {
  for (const k of Object.keys(o)) if (!allowed.includes(k)) errors.push(`${where}: unknown field "${k}"`);
};

const text = (v: unknown, max: number, where: string, errors: string[]): v is string => {
  if (typeof v !== 'string' || v.trim() === '') {
    errors.push(`${where}: must be a non-empty string`);
    return false;
  }
  if ([...v].length > max) errors.push(`${where}: longer than ${max} characters`);
  if (CONTROL.test(v)) errors.push(`${where}: control or bidi-override character`);
  // fromScene trims what it reads back, so a label with outer whitespace could not round-trip.
  if (v !== v.trim()) errors.push(`${where}: leading or trailing whitespace`);
  return true;
};

const optRef = (v: unknown, re: RegExp, where: string, errors: string[]): void => {
  if (v !== undefined && (typeof v !== 'string' || !re.test(v))) errors.push(`${where}: malformed reference`);
};

/** True iff the directed graph has a cycle (Kahn's algorithm). */
const hasCycle = (ids: readonly string[], edges: readonly { from: string; to: string }[]): boolean => {
  const indeg = new Map(ids.map((id) => [id, 0]));
  for (const e of edges) indeg.set(e.to, (indeg.get(e.to) ?? 0) + 1);
  const queue = ids.filter((id) => indeg.get(id) === 0);
  let seen = 0;
  while (queue.length > 0) {
    const id = queue.shift() as string;
    seen += 1;
    for (const e of edges)
      if (e.from === id) {
        const d = (indeg.get(e.to) ?? 0) - 1;
        indeg.set(e.to, d);
        if (d === 0) queue.push(e.to);
      }
  }
  return seen < ids.length;
};

/**
 * Validates an untrusted value as `diagram/v1`. Rules: closed object shapes (an unknown field such as `link` is an
 * error), at most 12 nodes and 16 edges, unique ids across nodes and edges, no dangling or self edges, no duplicate
 * (from, to, rel), every node carries a concept or a citation, every edge carries a citation or is a `requires` edge
 * between two concept nodes (the G2-approved SRV-KB `requires` relation is its reference), acyclic unless the layout
 * is `cycle`, `blank` only for the completion role and only naming existing ids.
 */
export const validate = (input: unknown): Result<DiagramSpec> => {
  const errors: string[] = [];
  if (!isObject(input)) return { ok: false, errors: ['diagram: must be an object'] };
  onlyKeys(input, ['id', 'layout', 'role', 'nodes', 'edges', 'blank'], 'diagram', errors);
  if (typeof input.id !== 'string' || !DIAGRAM_ID.test(input.id)) errors.push('diagram.id: must match dia:<slug>');
  if (!LAYOUTS.includes(input.layout as Layout)) errors.push('diagram.layout: unknown');
  if (!ROLES.includes(input.role as Role)) errors.push('diagram.role: unknown');
  const nodes = Array.isArray(input.nodes) ? input.nodes : [];
  const edges = Array.isArray(input.edges) ? input.edges : [];
  if (!Array.isArray(input.nodes) || nodes.length === 0) errors.push('diagram.nodes: must be a non-empty array');
  if (!Array.isArray(input.edges)) errors.push('diagram.edges: must be an array');
  if (nodes.length > LIMITS.nodes) errors.push(`diagram.nodes: more than ${LIMITS.nodes}`);
  if (edges.length > LIMITS.edges) errors.push(`diagram.edges: more than ${LIMITS.edges}`);

  const ids = new Set<string>();
  const nodeConcept = new Map<string, boolean>();
  const claim = (id: unknown, where: string): void => {
    if (typeof id !== 'string' || !ID.test(id)) errors.push(`${where}.id: must match ${ID.source}`);
    else if (ids.has(id)) errors.push(`${where}.id: duplicate "${id}"`);
    else ids.add(id);
  };
  nodes.forEach((n: unknown, i) => {
    const where = `diagram.nodes[${i}]`;
    if (!isObject(n)) return void errors.push(`${where}: must be an object`);
    onlyKeys(n, ['id', 'label', 'concept', 'cite'], where, errors);
    claim(n.id, where);
    text(n.label, LIMITS.nodeLabel, `${where}.label`, errors);
    optRef(n.concept, CONCEPT, `${where}.concept`, errors);
    optRef(n.cite, CITE, `${where}.cite`, errors);
    if (n.concept === undefined && n.cite === undefined) errors.push(`${where}: needs a concept or a cite`);
    if (typeof n.id === 'string') nodeConcept.set(n.id, typeof n.concept === 'string');
  });
  const triples = new Set<string>();
  edges.forEach((e: unknown, i) => {
    const where = `diagram.edges[${i}]`;
    if (!isObject(e)) return void errors.push(`${where}: must be an object`);
    onlyKeys(e, ['id', 'from', 'to', 'rel', 'label', 'cite'], where, errors);
    claim(e.id, where);
    if (!RELS.includes(e.rel as Rel)) errors.push(`${where}.rel: unknown`);
    if (e.label !== undefined) text(e.label, LIMITS.edgeLabel, `${where}.label`, errors);
    optRef(e.cite, CITE, `${where}.cite`, errors);
    for (const end of ['from', 'to'] as const)
      if (typeof e[end] !== 'string' || !nodeConcept.has(e[end] as string))
        errors.push(`${where}.${end}: names no node (dangling)`);
    if (e.from === e.to) errors.push(`${where}: self edge`);
    const t = `${String(e.from)}|${String(e.to)}|${String(e.rel)}`;
    if (triples.has(t)) errors.push(`${where}: duplicate edge ${t}`);
    triples.add(t);
    const conceptBacked = e.rel === 'requires' && nodeConcept.get(e.from as string) && nodeConcept.get(e.to as string);
    if (e.cite === undefined && !conceptBacked)
      errors.push(`${where}: needs a cite (only a requires edge between two concept nodes may omit it)`);
  });
  if (input.blank !== undefined) {
    if (!Array.isArray(input.blank)) errors.push('diagram.blank: must be an array');
    else {
      if (input.role !== 'completion') errors.push('diagram.blank: only for the completion role');
      for (const b of input.blank)
        if (typeof b !== 'string' || !ids.has(b)) errors.push(`diagram.blank: "${String(b)}" names no node or edge`);
      if (new Set(input.blank).size !== input.blank.length) errors.push('diagram.blank: duplicates');
      if (input.role === 'completion' && input.blank.length === 0) errors.push('diagram.blank: the completion role needs one');
    }
  } else if (input.role === 'completion') errors.push('diagram.blank: the completion role needs one');
  if (errors.length > 0) return { ok: false, errors };
  const spec = input as unknown as DiagramSpec;
  if (spec.layout !== 'cycle' && hasCycle(spec.nodes.map((n) => n.id), spec.edges))
    return { ok: false, errors: [`diagram: cycle in a ${spec.layout} layout (only "cycle" allows one)`] };
  return { ok: true, value: spec };
};

// ---------------------------------------------------------------------------------------------------------------
// Layout: deterministic, a function of the spec only (no randomness, no measured text).

export const BOX = { w: 200, h: 72, gapX: 96, gapY: 72 } as const;

export interface Point {
  x: number;
  y: number;
}

/** Longest-path layers (a node sits one layer after its deepest predecessor); input order breaks every tie. */
const layers = (spec: DiagramSpec): string[][] => {
  const depth = new Map<string, number>(spec.nodes.map((n) => [n.id, 0]));
  // At most |nodes| relaxation rounds settle a DAG's longest paths.
  for (let round = 0; round < spec.nodes.length; round += 1)
    for (const e of spec.edges) depth.set(e.to, Math.max(depth.get(e.to) ?? 0, (depth.get(e.from) ?? 0) + 1));
  const out: string[][] = [];
  for (const n of spec.nodes) (out[depth.get(n.id) ?? 0] ??= []).push(n.id);
  // One barycentre pass: order a layer by the mean position of its predecessors in the previous layer.
  for (let l = 1; l < out.length; l += 1) {
    const prev = new Map((out[l - 1] ?? []).map((id, i) => [id, i]));
    const bary = (id: string): number => {
      const ps = spec.edges.filter((e) => e.to === id && prev.has(e.from)).map((e) => prev.get(e.from) as number);
      return ps.length === 0 ? Number.POSITIVE_INFINITY : ps.reduce((a, b) => a + b, 0) / ps.length;
    };
    const order = new Map((out[l] ?? []).map((id, i) => [id, i]));
    out[l] = [...(out[l] ?? [])].sort((a, b) => bary(a) - bary(b) || (order.get(a) ?? 0) - (order.get(b) ?? 0));
  }
  return out.filter((layer) => layer.length > 0);
};

/** Top-left corner of every node's box. */
export const layout = (spec: DiagramSpec): Map<string, Point> => {
  const pos = new Map<string, Point>();
  const stepX = BOX.w + BOX.gapX;
  const stepY = BOX.h + BOX.gapY;
  if (spec.layout === 'sequence') spec.nodes.forEach((n, i) => pos.set(n.id, { x: i * stepX, y: 0 }));
  else if (spec.layout === 'cycle') {
    const k = spec.nodes.length;
    const r = Math.max(stepX, (k * stepX) / (2 * Math.PI));
    spec.nodes.forEach((n, i) => {
      const a = -Math.PI / 2 + (2 * Math.PI * i) / k;
      pos.set(n.id, { x: Math.round(r + r * Math.cos(a)), y: Math.round(r + r * Math.sin(a)) });
    });
  } else {
    const ls = layers(spec);
    const widest = Math.max(...ls.map((l) => l.length));
    ls.forEach((layer, li) =>
      layer.forEach((id, i) => {
        const offset = ((widest - layer.length) / 2 + i) * (spec.layout === 'flow-lr' ? stepY : stepX);
        pos.set(id, spec.layout === 'flow-lr' ? { x: li * stepX, y: offset } : { x: offset, y: li * stepY });
      }),
    );
  }
  return pos;
};

// ---------------------------------------------------------------------------------------------------------------
// Conversion to Excalidraw skeletons.

export const BLANK_LABEL = '?';
/** Gap between a box border and an arrow end, in scene pixels. */
export const ARROW_GAP = 6;

/** The segment between two boxes (top-left corners) along their centre line, clipped at each border plus a gap. */
export const borderSegment = (a: Point, b: Point): [Point, Point] => {
  const ca = { x: a.x + BOX.w / 2, y: a.y + BOX.h / 2 };
  const cb = { x: b.x + BOX.w / 2, y: b.y + BOX.h / 2 };
  const dx = cb.x - ca.x;
  const dy = cb.y - ca.y;
  const len = Math.hypot(dx, dy);
  // Distance from a centre to its border along (dx, dy), then the gap.
  const t = Math.min(dx === 0 ? Infinity : BOX.w / 2 / Math.abs(dx), dy === 0 ? Infinity : BOX.h / 2 / Math.abs(dy));
  const off = t * len + ARROW_GAP;
  const ux = dx / len;
  const uy = dy / len;
  const r = (v: number) => Math.round(v * 100) / 100;
  return [
    { x: r(ca.x + ux * off), y: r(ca.y + uy * off) },
    { x: r(cb.x - ux * off), y: r(cb.y - uy * off) },
  ];
};
export const elementId = (spec: DiagramSpec, localId: string): string => `${spec.id}/${localId}`;

/** The element skeletons of a valid spec: one labelled rectangle per node, one bound arrow per shown edge. */
export const toSkeleton = (spec: DiagramSpec): ExcalidrawElementSkeleton[] => {
  const pos = layout(spec);
  const blank = new Set(spec.blank ?? []);
  const locked = spec.role === 'worked';
  const common = { roughness: 0, strokeWidth: 1, locked } as const;
  const shapes: ExcalidrawElementSkeleton[] = spec.nodes.map((n) => {
    const p = pos.get(n.id) as Point;
    return {
      type: 'rectangle',
      id: elementId(spec, n.id),
      x: p.x,
      y: p.y,
      width: BOX.w,
      height: BOX.h,
      ...common,
      // A filled box: Excalidraw binds an arrow that starts or ends anywhere inside a filled shape, but only near the
      // outline of a transparent one (run 2: a centre-to-centre drag stayed unbound).
      backgroundColor: '#ffffff',
      fillStyle: 'solid',
      label: { text: blank.has(n.id) ? BLANK_LABEL : n.label },
      customData: { diagram: spec.id, node: n.id, role: spec.role, concept: n.concept, cite: n.cite, blank: blank.has(n.id) },
    };
  });
  // Draw role: the nodes are given, the learner draws the edges. Completion role: blanked edges are left out.
  const shown = spec.role === 'draw' ? [] : spec.edges.filter((e) => !blank.has(e.id));
  const arrows: ExcalidrawElementSkeleton[] = shown.map((e) => {
    const a = pos.get(e.from) as Point;
    const b = pos.get(e.to) as Point;
    // From border to border along the centre line (the skeleton API binds but keeps the given points; centre to
    // centre put arrowheads and labels inside the boxes, measured in the first browser run).
    const [start, end] = borderSegment(a, b);
    const dx = end.x - start.x;
    const dy = end.y - start.y;
    return {
      type: 'arrow',
      id: elementId(spec, e.id),
      x: start.x,
      y: start.y,
      width: Math.abs(dx),
      height: Math.abs(dy),
      points: [
        [0, 0],
        [dx, dy],
      ],
      ...common,
      start: { id: elementId(spec, e.from) },
      end: { id: elementId(spec, e.to) },
      ...(e.label === undefined ? {} : { label: { text: e.label } }),
      customData: { diagram: spec.id, edge: e.id, rel: e.rel, cite: e.cite },
    };
  });
  return [...shapes, ...arrows];
};

/** `convertToExcalidrawElements` of the skeletons with our ids kept; `convert` is injected (pure module). */
export const toExcalidraw = <E>(
  spec: DiagramSpec,
  convert: (s: ExcalidrawElementSkeleton[], o: { regenerateIds: boolean }) => E,
): E => convert(toSkeleton(spec), { regenerateIds: false });

// ---------------------------------------------------------------------------------------------------------------
// Reading a scene back, and the scene validator.

/** The fields of a scene element this module reads; any real Excalidraw element satisfies it. */
export interface SceneElement {
  id: string;
  type: string;
  isDeleted?: boolean;
  text?: string;
  /** The text before Excalidraw wrapped it to its container's width (wrapping inserts line breaks into `text`). */
  originalText?: string;
  containerId?: string | null;
  link?: string | null;
  startBinding?: { elementId: string } | null;
  endBinding?: { elementId: string } | null;
  customData?: Record<string, unknown>;
}

export interface GraphNode {
  id: string;
  label: string;
  concept?: string;
}
export interface GraphEdge {
  from: string;
  to: string;
  rel?: Rel;
  label?: string;
}
export interface Graph {
  nodes: GraphNode[];
  edges: GraphEdge[];
  /** Arrows without a shape at both ends, and text outside any shape or arrow: reported, never graded. */
  unboundArrows: number;
  freeTexts: number;
}

const SHAPES = new Set(['rectangle', 'ellipse', 'diamond']);

/**
 * Reduces a scene to its graph: a shape with bound text is a node labelled by that text (a shape without text is a
 * node with an empty label); an arrow bound at both ends to shapes is an edge. Node ids are the `customData.node` of
 * a converted diagram, else the element id. Deleted elements are ignored.
 */
export const fromScene = (elements: readonly SceneElement[]): Graph => {
  const live = elements.filter((e) => e.isDeleted !== true);
  const byId = new Map(live.map((e) => [e.id, e]));
  const textOf = new Map<string, string>();
  let freeTexts = 0;
  for (const t of live)
    if (t.type === 'text') {
      const c = t.containerId == null ? undefined : byId.get(t.containerId);
      if (c === undefined) freeTexts += 1;
      else textOf.set(c.id, (t.originalText ?? t.text ?? '').trim());
    }
  // A converted node keeps its spec id only while the element id still says so: a duplicated element (Ctrl+D) copies
  // customData under a new id and is read as a new node.
  const nodeId = (e: SceneElement): string => {
    const d = e.customData;
    return typeof d?.node === 'string' && typeof d.diagram === 'string' && e.id === `${d.diagram}/${d.node}` ? d.node : e.id;
  };
  const nodes: GraphNode[] = live
    .filter((e) => SHAPES.has(e.type))
    .map((e) => ({
      id: nodeId(e),
      label: textOf.get(e.id) ?? '',
      ...(typeof e.customData?.concept === 'string' ? { concept: e.customData.concept } : {}),
    }));
  const edges: GraphEdge[] = [];
  let unboundArrows = 0;
  for (const a of live) {
    if (a.type !== 'arrow') continue;
    const s = a.startBinding == null ? undefined : byId.get(a.startBinding.elementId);
    const t = a.endBinding == null ? undefined : byId.get(a.endBinding.elementId);
    if (s === undefined || t === undefined || !SHAPES.has(s.type) || !SHAPES.has(t.type)) {
      unboundArrows += 1;
      continue;
    }
    const rel = a.customData?.rel;
    const label = textOf.get(a.id);
    edges.push({
      from: nodeId(s),
      to: nodeId(t),
      ...(RELS.includes(rel as Rel) ? { rel: rel as Rel } : {}),
      ...(label === undefined || label === '' ? {} : { label }),
    });
  }
  return { nodes, edges, unboundArrows, freeTexts };
};

/** Element kinds a stored or served scene may hold; `image`, `embeddable`, `iframe` and `magicframe` are refused. */
export const SCENE_TYPES = new Set(['rectangle', 'ellipse', 'diamond', 'arrow', 'line', 'freedraw', 'text', 'frame']);

/**
 * Validates an untrusted scene `{elements, files?}` before it is stored or served: only `SCENE_TYPES`, no `link` on
 * any element, no `files` (images), at most 500 elements and 512 KiB of JSON (*chosen*).
 */
export const validateScene = (scene: unknown): Result<SceneElement[]> => {
  const errors: string[] = [];
  if (!isObject(scene) || !Array.isArray(scene.elements)) return { ok: false, errors: ['scene: needs elements'] };
  const bytes = new TextEncoder().encode(JSON.stringify(scene)).length;
  if (bytes > LIMITS.sceneBytes) errors.push(`scene: ${bytes} bytes > ${LIMITS.sceneBytes}`);
  if (scene.elements.length > LIMITS.sceneElements) errors.push(`scene: more than ${LIMITS.sceneElements} elements`);
  if (isObject(scene.files) && Object.keys(scene.files).length > 0) errors.push('scene.files: images are refused');
  else if (scene.files !== undefined && scene.files !== null && !isObject(scene.files)) errors.push('scene.files: malformed');
  scene.elements.forEach((e: unknown, i) => {
    if (!isObject(e) || typeof e.id !== 'string' || typeof e.type !== 'string')
      return void errors.push(`scene.elements[${i}]: malformed`);
    if (!SCENE_TYPES.has(e.type)) errors.push(`scene.elements[${i}]: type "${e.type}" refused`);
    if (e.link !== undefined && e.link !== null) errors.push(`scene.elements[${i}]: link refused`);
  });
  return errors.length > 0 ? { ok: false, errors } : { ok: true, value: scene.elements as SceneElement[] };
};

// ---------------------------------------------------------------------------------------------------------------
// Text equivalent (accessibility, the adversarial reviewer, the notebook fallback).

export type Lang = 'en' | 'ru';
const WORDS: Record<Lang, Record<Rel, string> & { nodes: string; edges: string; none: string; blank: string; link: string }> = {
  en: {
    requires: 'requires', causes: 'causes', part_of: 'is part of', produces: 'produces', flows_to: 'flows to',
    contrasts: 'contrasts with', nodes: 'Nodes', edges: 'Connections', none: 'none', blank: '(blank)', link: 'is linked to',
  },
  ru: {
    requires: 'требует', causes: 'вызывает', part_of: 'входит в', produces: 'производит', flows_to: 'переходит в',
    contrasts: 'противопоставляется', nodes: 'Узлы', edges: 'Связи', none: 'нет', blank: '(пропуск)', link: 'связан с',
  },
};

/** What a learner is shown of a spec, as a graph: blanked labels hidden, blanked edges and draw-role edges absent. */
export const shownGraph = (spec: DiagramSpec): Graph => {
  const blank = new Set(spec.blank ?? []);
  return {
    nodes: spec.nodes.map((n) => ({ id: n.id, label: blank.has(n.id) ? '' : n.label })),
    edges:
      spec.role === 'draw'
        ? []
        : spec.edges
            .filter((e) => !blank.has(e.id))
            .map((e) => ({ from: e.from, to: e.to, rel: e.rel, ...(e.label === undefined ? {} : { label: e.label }) })),
    unboundArrows: 0,
    freeTexts: 0,
  };
};

/** One line per node, then one line per edge: "A → requires → B (label)". Deterministic; plain text only. */
export const toText = (g: Graph, lang: Lang): string => {
  const w = WORDS[lang];
  const name = new Map(g.nodes.map((n) => [n.id, n.label === '' ? w.blank : n.label]));
  const lines = [`${w.nodes}:`, ...g.nodes.map((n) => `- ${name.get(n.id) ?? n.id}`), `${w.edges}:`];
  if (g.edges.length === 0) lines.push(`- ${w.none}`);
  for (const e of g.edges)
    lines.push(
      `- ${name.get(e.from) ?? e.from} → ${e.rel === undefined ? w.link : w[e.rel]} → ${name.get(e.to) ?? e.to}` +
        (e.label === undefined ? '' : ` (${e.label})`),
    );
  return lines.join('\n');
};

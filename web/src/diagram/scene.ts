// WEB-DIAGRAM FR-DIAGRAM-6 (fromScene), FR-DIAGRAM-7 (validateScene), FR-DIAGRAM-9 (the in-session guard) and the
// keyboard form's scene edits (FR-DIAGRAM-12): pure functions over scene elements. Only types from the package.
import { BOUNDS, CANVAS_FONT_FAMILY } from './bounds';
import { borderSegment, elementId, type CanvasRole, type DiagramSpec, type Pair, shownEdges } from './spec';

/** The fields of a scene element this module reads or writes; any real Excalidraw element satisfies it. */
export interface SceneElement {
  readonly id: string;
  readonly type: string;
  readonly isDeleted?: boolean;
  readonly x?: number;
  readonly y?: number;
  readonly width?: number;
  readonly height?: number;
  readonly angle?: number;
  readonly locked?: boolean;
  readonly text?: string;
  readonly originalText?: string;
  readonly fontFamily?: unknown;
  readonly containerId?: string | null;
  readonly link?: string | null;
  readonly points?: readonly (readonly number[])[];
  readonly startArrowhead?: string | null;
  readonly endArrowhead?: string | null;
  readonly startBinding?: { readonly elementId: string } | null;
  readonly endBinding?: { readonly elementId: string } | null;
  readonly boundElements?: readonly { readonly id: string; readonly type: string }[] | null;
  readonly customData?: Readonly<Record<string, unknown>>;
  readonly version?: number;
  readonly versionNonce?: number;
}

// ---------------------------------------------------------------------------------------------------------------
// FR-DIAGRAM-6: reading a scene.

export interface Reading {
  pairs: Pair[];
  unbound_arrows: number;
  undirected_arrows: number;
  free_texts: number;
  new_shapes: number;
}

const SHAPES = new Set(['rectangle', 'ellipse', 'diamond']);
const live = (elements: readonly SceneElement[]) => elements.filter((e) => e.isDeleted !== true);

/** The given node an element is, by its element id `<diagram id>/<node id>` (a duplicate has another id). */
export const givenNodes = (spec: DiagramSpec): Map<string, string> =>
  new Map(spec.nodes.map((n) => [elementId(spec, n.id), n.id]));

/** The pair an arrow gives, or why it gives none. */
export const arrowPair = (
  a: SceneElement,
  given: ReadonlyMap<string, string>,
  liveIds: ReadonlySet<string>,
): { pair: Pair } | { unbound: true } | { undirected: true } => {
  const s = a.startBinding?.elementId;
  const t = a.endBinding?.elementId;
  const from = s !== undefined && liveIds.has(s) ? given.get(s) : undefined;
  const to = t !== undefined && liveIds.has(t) ? given.get(t) : undefined;
  if (from === undefined || to === undefined || from === to) return { unbound: true };
  const start = a.startArrowhead != null;
  const end = a.endArrowhead != null;
  if (start === end) return { undirected: true };
  return { pair: end ? [from, to] : [to, from] };
};

const pairKey = (p: Pair) => `${p[0]}\u0000${p[1]}`;
export const dedupe = (pairs: readonly Pair[]): Pair[] => {
  const seen = new Map<string, Pair>();
  for (const p of pairs) if (!seen.has(pairKey(p))) seen.set(pairKey(p), [p[0], p[1]]);
  return [...seen.values()];
};

/** Pure: the pairs of the arrows bound at both ends to given nodes with one arrowhead, and the counts of the rest. */
export const fromScene = (elements: readonly SceneElement[], spec: DiagramSpec): Reading => {
  const els = live(elements);
  const ids = new Set(els.map((e) => e.id));
  const given = givenNodes(spec);
  const out: Reading = { pairs: [], unbound_arrows: 0, undirected_arrows: 0, free_texts: 0, new_shapes: 0 };
  for (const e of els) {
    if (e.type === 'arrow') {
      const r = arrowPair(e, given, ids);
      if ('pair' in r) out.pairs.push(r.pair);
      else if ('unbound' in r) out.unbound_arrows += 1;
      else out.undirected_arrows += 1;
    } else if (e.type === 'text') {
      if (e.containerId == null || !ids.has(e.containerId)) out.free_texts += 1;
    } else if (!given.has(e.id)) out.new_shapes += 1;
  }
  out.pairs = dedupe(out.pairs);
  return out;
};

// ---------------------------------------------------------------------------------------------------------------
// FR-DIAGRAM-7: validateScene.

export const SCENE_TYPES = new Set(['rectangle', 'ellipse', 'diamond', 'arrow', 'line', 'freedraw', 'text']);
export type SceneCode = 'scene_invalid' | 'scene_too_large' | 'element_type_refused' | 'link_refused' | 'files_refused' | 'font_refused';
export type SceneResult =
  | { ok: true; value: { elements: SceneElement[] } }
  | { ok: false; code: SceneCode; codes: SceneCode[]; errors: string[] };

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);

/** The element rules of FR-DIAGRAM-7, shared with the guard: why an element is refused, or nothing. */
export const elementFaults = (e: Record<string, unknown>): SceneCode[] => {
  const out: SceneCode[] = [];
  if (typeof e.type !== 'string' || !SCENE_TYPES.has(e.type)) out.push('element_type_refused');
  if (e.link !== undefined && e.link !== null) out.push('link_refused');
  if (e.type === 'text' && e.fontFamily !== CANVAS_FONT_FAMILY) out.push('font_refused');
  return out;
};

/** Pure: refuses, with every reason, what may not reach or leave the canvas. Never repairs. */
export const validateScene = (scene: unknown): SceneResult => {
  const codes = new Set<SceneCode>();
  const errors: string[] = [];
  const refuse = (code: SceneCode, why: string) => {
    codes.add(code);
    errors.push(`${code}: ${why}`);
  };
  if (!isObject(scene)) refuse('scene_invalid', 'not an object');
  else {
    for (const k of Object.keys(scene)) if (k !== 'elements' && k !== 'files') refuse('scene_invalid', `top-level key "${k}"`);
    if (!Array.isArray(scene.elements)) refuse('scene_invalid', 'elements is missing or not an array');
    else {
      if (scene.elements.length > BOUNDS.scene_elements) refuse('scene_too_large', `more than ${BOUNDS.scene_elements} elements`);
      const bytes = new TextEncoder().encode(JSON.stringify(scene)).length;
      if (bytes > BOUNDS.scene_json_bytes) refuse('scene_too_large', `${bytes} bytes of JSON`);
      (scene.elements as unknown[]).forEach((e, i) => {
        if (!isObject(e) || typeof e.id !== 'string' || typeof e.type !== 'string')
          return refuse('scene_invalid', `elements[${i}] is malformed`);
        for (const code of elementFaults(e)) refuse(code, `elements[${i}] (${e.type})`);
      });
    }
    if ('files' in scene && scene.files !== undefined) {
      if (!isObject(scene.files)) refuse('files_refused', 'files is malformed');
      else if (Object.keys(scene.files).length > 0) refuse('files_refused', 'files is not empty');
    }
  }
  if (codes.size > 0) return { ok: false, code: [...codes][0] as SceneCode, codes: [...codes], errors };
  return { ok: true, value: { elements: (scene as { elements: SceneElement[] }).elements } };
};

// ---------------------------------------------------------------------------------------------------------------
// FR-DIAGRAM-9: the in-session guard.

/** The built elements the guard keeps: given nodes and shown edges, each with its bound label. */
export interface Protected { nodes: Set<string>; edges: Set<string> }
export const protectedIds = (spec: DiagramSpec, role: CanvasRole): Protected => ({
  nodes: new Set(spec.nodes.map((n) => elementId(spec, n.id))),
  edges: new Set(shownEdges(spec, role).map((e) => elementId(spec, e.id))),
});

const labelOf = (elements: readonly SceneElement[], containerId: string) =>
  elements.find((e) => e.type === 'text' && e.containerId === containerId);
const labelText = (t: SceneElement | undefined) =>
  t === undefined ? '' : `${t.isDeleted === true ? 'deleted:' : ''}${t.originalText ?? t.text ?? ''}`;
const same = (a: unknown, b: unknown) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

const NODE_FIELDS = ['x', 'y', 'width', 'height', 'angle', 'locked', 'isDeleted'] as const;
const EDGE_FIELDS = ['x', 'y', 'points', 'startArrowhead', 'endArrowhead', 'locked', 'isDeleted'] as const;

const changed = (now: SceneElement | undefined, base: SceneElement, fields: readonly (keyof SceneElement)[]) =>
  now === undefined ||
  fields.some((f) => !same(now[f] ?? (f === 'isDeleted' ? false : undefined), base[f] ?? (f === 'isDeleted' ? false : undefined)));
const bindingsChanged = (now: SceneElement | undefined, base: SceneElement) =>
  now === undefined ||
  now.startBinding?.elementId !== base.startBinding?.elementId ||
  now.endBinding?.elementId !== base.endBinding?.elementId;

const bump = <E extends SceneElement>(e: E, version: number): E =>
  ({ ...e, version: version + 1, versionNonce: (e.versionNonce ?? 0) + 1 }) as E;

/**
 * Pure: the scene the guard leaves. Links are set to null, refused elements removed, foreign fonts reset, and every
 * protected element (with its bound label) that was unlocked, moved, edited or deleted is restored from `baseline`.
 * `changed` is false when nothing needed a fix, so the caller makes no update.
 */
export const guard = <E extends SceneElement>(
  elements: readonly E[],
  baseline: readonly E[],
  keep: Protected,
): { elements: E[]; changed: boolean } => {
  let dirty = false;
  const byId = new Map(elements.map((e) => [e.id, e]));
  const restore = new Map<string, E>();
  const check = (id: string, fields: readonly (keyof SceneElement)[], edge: boolean) => {
    const base = baseline.find((b) => b.id === id);
    if (base === undefined) return;
    const now = byId.get(id);
    const baseLabel = labelOf(baseline, id);
    const nowLabel = baseLabel === undefined ? undefined : byId.get(baseLabel.id);
    // The container must list exactly its baseline label among its bound texts (the package's label editor can drop
    // that entry and then bind a second label); other bound elements (a learner's arrows) are kept.
    const texts = (now?.boundElements ?? []).filter((b) => b.type === 'text').map((b) => b.id);
    const labelEntryWrong = baseLabel !== undefined && (texts.length !== 1 || texts[0] !== baseLabel.id);
    if (changed(now, base, fields) || (edge && bindingsChanged(now, base)) || labelEntryWrong) {
      const kept = (now?.boundElements ?? base.boundElements ?? []).filter((b) => b.type !== 'text');
      const bound = baseLabel === undefined ? kept : [...kept, { id: baseLabel.id, type: 'text' }];
      restore.set(id, bump({ ...structuredClone(base), boundElements: bound } as E, now?.version ?? base.version ?? 0));
    }
    if (baseLabel !== undefined && labelText(nowLabel) !== labelText(baseLabel))
      restore.set(baseLabel.id, bump(structuredClone(baseLabel) as E, nowLabel?.version ?? baseLabel.version ?? 0));
    // Any other live text bound to the protected element (a second label) is marked deleted.
    for (const t of elements)
      if (t.type === 'text' && t.containerId === id && t.id !== baseLabel?.id && t.isDeleted !== true)
        restore.set(t.id, bump({ ...t, isDeleted: true } as E, t.version ?? 0));
  };
  for (const id of keep.nodes) check(id, NODE_FIELDS, false);
  for (const id of keep.edges) check(id, EDGE_FIELDS, true);
  const out: E[] = [];
  for (const e of elements) {
    const r = restore.get(e.id);
    if (r !== undefined) {
      out.push(r);
      restore.delete(e.id);
      dirty = true;
      continue;
    }
    const faults = elementFaults(e as unknown as Record<string, unknown>);
    // Refused types go even when marked deleted: validateScene refuses them in any state.
    if (faults.includes('element_type_refused')) {
      dirty = true;
      continue;
    }
    let fixed: E = e;
    if (faults.includes('link_refused')) fixed = { ...fixed, link: null };
    if (faults.includes('font_refused')) fixed = { ...fixed, fontFamily: CANVAS_FONT_FAMILY };
    if (fixed !== e) {
      dirty = true;
      out.push(bump(fixed, e.version ?? 0));
    } else out.push(e);
  }
  // Protected elements missing from the scene altogether.
  for (const r of restore.values()) {
    out.push(r);
    dirty = true;
  }
  return { elements: out, changed: dirty };
};

// ---------------------------------------------------------------------------------------------------------------
// FR-DIAGRAM-12: the keyboard form edits the scene.

/** An arrow skeleton from node box `a` to node box `b`, border to border, one end arrowhead, a fresh id. */
export const pairArrowSkeleton = (a: SceneElement, b: SceneElement, id: string) => {
  const box = (e: SceneElement) => ({ x: e.x ?? 0, y: e.y ?? 0, width: e.width ?? 0, height: e.height ?? 0 });
  const [start, end] = borderSegment(box(a), box(b));
  return {
    type: 'arrow' as const,
    id,
    x: start.x,
    y: start.y,
    width: Math.abs(end.x - start.x),
    height: Math.abs(end.y - start.y),
    points: [[0, 0], [end.x - start.x, end.y - start.y]] as [number, number][],
    roughness: 0,
    strokeWidth: 1,
    startArrowhead: null,
    endArrowhead: 'arrow' as const,
  };
};

/** Binds a converted arrow to the two given node elements (both directions of the binding). */
export const bindPair = <E extends SceneElement>(elements: readonly E[], arrow: E, fromEl: string, toEl: string): E[] => {
  const bound = {
    ...arrow,
    startBinding: { elementId: fromEl, focus: 0, gap: 6 },
    endBinding: { elementId: toEl, focus: 0, gap: 6 },
  } as E;
  const withArrow = elements.map((e) =>
    e.id === fromEl || e.id === toEl
      ? ({ ...e, boundElements: [...(e.boundElements ?? []), { id: arrow.id, type: 'arrow' }] } as E)
      : e,
  );
  return [...withArrow, bound];
};

/** Marks deleted every live arrow that gives `pair`, except the elements in `exclude` (the shown edges). */
export const removePair = <E extends SceneElement>(
  elements: readonly E[],
  spec: DiagramSpec,
  pair: Pair,
  exclude: ReadonlySet<string>,
): E[] => {
  const ids = new Set(live(elements).map((e) => e.id));
  const given = givenNodes(spec);
  return elements.map((e) => {
    if (e.type !== 'arrow' || e.isDeleted === true || exclude.has(e.id)) return e;
    const r = arrowPair(e, given, ids);
    return 'pair' in r && r.pair[0] === pair[0] && r.pair[1] === pair[1] ? bump({ ...e, isDeleted: true }, e.version ?? 0) : e;
  });
};

/** The scene a completion or draw view reads (FR-DIAGRAM-13): without the shown edges' arrows and their labels. */
export const withoutShown = <E extends SceneElement>(elements: readonly E[], spec: DiagramSpec, role: CanvasRole): E[] => {
  const shown = new Set(shownEdges(spec, role).map((e) => elementId(spec, e.id)));
  return elements.filter((e) => !shown.has(e.id) && !(e.type === 'text' && e.containerId != null && shown.has(e.containerId)));
};

/** A fresh element id for a keyboard-added arrow: never `<diagram id>/<edge id>`. */
export const freshArrowId = (spec: DiagramSpec, n: number): string => `kbd-${spec.id.slice(4)}-${n}-${Date.now().toString(36)}`;

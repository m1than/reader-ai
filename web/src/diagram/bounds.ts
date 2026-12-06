// WEB-DIAGRAM `bounds`: the *chosen* values (ADR-0039 A5) from ADR-0047 Decisions 2 and 3, the spike's scene caps and
// this module's own choices. Tests read them from here.
export const BOUNDS = {
  nodes: { min: 2, max: 12 },
  edges: { min: 1, max: 16 },
  node_label_chars: 60,
  edge_label_chars: 40,
  local_id_chars: 32,
  diagram_id_chars: 64,
  scene_elements: 500,
  scene_json_bytes: 524288,
  response_pairs: 32,
  accessible_name_labels: 3,
  event_retries: 3,
  event_retry_delays_s: [1, 2, 4],
} as const;

/** Excalidraw's id of the canvas family, Excalifont (FR-DIAGRAM-4, FR-DIAGRAM-7). */
export const CANVAS_FONT_FAMILY = 5;
/** ADR-0047 open question 6, answered by the owner: clean lines. */
export const ROUGHNESS = 0;

// Entry links to the freshness card (WEB-FRESH FR-FRESHUI-8). No imports, so the shell's route table and the source
// and course lists use it without pulling in the card's lazy chunk. The ids are the forms the material lists carry
// (a reader.yaml id under SRV-CONFIG FR-CONFIG-18, an upload's `up-<12 hex>`, or a uuid), plus no `%`.

const MATERIAL_ID_MAX = 64;
const FORBIDDEN = /[\s\p{C}\p{Z}/%]/u;

export const isMaterialId = (id: string): boolean =>
  id !== '' && id !== '.' && id !== '..' && [...id].length <= MATERIAL_ID_MAX && !FORBIDDEN.test(id);

/** The card's same-origin path for a material, or null when the id is outside the rule (then no link is shown). */
export const freshnessHref = (id: string): string | null => (isMaterialId(id) ? `/materials/${encodeURIComponent(id)}/freshness` : null);

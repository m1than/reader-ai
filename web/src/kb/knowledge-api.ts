// WEB-KB FR-KBUI-12: the client of SRV-KB FR-KB-22's routes and of SRV-SEARCH's open and SRV-INGEST's materials, built
// from the shell's fetch and 401 hook. Every response is validated with valibot before a page uses it; an unknown kind,
// state, origin, author, mark, link type or direction is a bad response (never shown as received: these values pick words).
import * as v from 'valibot';
import { ApiError, type ApiDeps } from '../app/api';

const count = v.pipe(v.number(), v.integer(), v.minValue(0));
// SRV-KB's kinds (server/src/reader/kb/model.py KINDS).
const KIND = ['conclusion', 'tradeoff', 'decision', 'measurement', 'definition', 'erratum', 'open_question'] as const;
const STATE = ['proposed', 'active', 'superseded', 'orphaned', 'rejected'] as const;
const ORIGIN = ['taxonomy', 'finding', 'user'] as const;
const MARK = ['no_findings', 'no_concepts', 'skim', 'prerequisite', 'read'] as const;
const LINK_TYPE = ['supports', 'contradicts', 'supersedes', 'depends_on'] as const;

/** A sector row (SRV-KB `_sector_row`): the top level, and each child. */
const SectorRow = v.object({
  id: v.string(),
  title: v.string(),
  origin: v.picklist(ORIGIN),
  children: count,
  findings: count,
});
const Sectors = v.object({ sectors: v.array(SectorRow) });

/** A finding id as a path segment: canonical only (INV-KBUI-5, server/src/reader/kb/routes.py `_canonical_uuid`). */
const FindingId = v.pipe(v.string(), v.regex(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/));

/** A finding row (SRV-KB `_row`): the review queue's rows and a sector's findings. */
const FindingRow = v.object({
  id: FindingId,
  kind: v.picklist(KIND),
  body: v.string(),
  origin: v.string(),
  author: v.picklist(['learner', 'agent']),
  status: v.string(),
  state: v.picklist(STATE),
  verified: v.boolean(),
  credibility: v.nullable(count),
  lesson_id: v.nullable(v.string()),
  cell_id: v.nullable(v.string()),
  sectors: v.array(v.string()),
  concepts: v.array(v.string()),
  created_at: v.string(),
  decided_at: v.nullable(v.string()),
});

const Sector = v.object({
  id: v.string(),
  title: v.string(),
  origin: v.picklist(ORIGIN),
  parent: v.nullable(v.string()),
  children: v.array(SectorRow),
  related: v.array(v.string()),
  findings: v.array(FindingRow),
  findings_total: count,
});

const Finding = v.object({
  ...FindingRow.entries,
  superseded_by: v.array(FindingId),
  citations: v.array(v.object({ spn: v.string(), quote_sha256: v.string(), live: v.boolean() })),
  links: v.array(
    v.object({
      id: v.string(),
      type: v.picklist(LINK_TYPE),
      direction: v.picklist(['out', 'in']),
      other: v.object({ finding: FindingId }),
    }),
  ),
});

const Review = v.object({
  proposed: v.array(FindingRow),
  orphaned: v.array(FindingRow),
  proposed_total: count,
  orphaned_total: count,
});

const Decision = v.object({ status: v.string() });

const Turned = v.object({
  material: v.string(),
  registry_version: count,
  sections: v.array(
    v.object({
      seq: count,
      level: count,
      title: v.string(),
      pages: v.nullable(v.array(count)),
      findings: count,
      sectors: v.array(v.string()),
      concepts: v.array(v.string()),
      mark: v.picklist(MARK),
      missing: v.array(v.object({ concept: v.string(), sectors: v.array(v.string()) })),
    }),
  ),
});

const Materials = v.object({
  materials: v.array(
    v.object({
      sha256: v.string(),
      title: v.string(),
      status: v.string(),
      page_count: v.nullable(count),
    }),
  ),
});

/** SRV-SEARCH's open response (cards.py `to_json`): the card's text is used only under the checks of FR-KBUI-7. */
const Open = v.object({
  brain_version: v.string(),
  policy_version: v.string(),
  budget: count,
  cards: v.array(
    v.object({
      id: v.string(),
      layer: v.string(),
      title: v.string(),
      text: v.string(),
      cite: v.array(v.object({ spn: v.string(), quote_sha256: v.string() })),
      more: v.optional(v.boolean()),
    }),
  ),
});

/** The response schemas, by route: contract.test.ts parses every route entry of the fixture with them. */
export const schemas = {
  sectors: Sectors,
  sector: Sector,
  finding: Finding,
  review: Review,
  decision: Decision,
  turned: Turned,
  materials: Materials,
  open: Open,
} as const;

export type KbSectorRow = v.InferOutput<typeof SectorRow>;
export type KbFindingRow = v.InferOutput<typeof FindingRow>;
export type KbSector = v.InferOutput<typeof Sector>;
export type KbFinding = v.InferOutput<typeof Finding>;
export type KbReview = v.InferOutput<typeof Review>;
export type KbTurned = v.InferOutput<typeof Turned>;
export type KbMaterials = v.InferOutput<typeof Materials>;
export type KbOpen = v.InferOutput<typeof Open>;
export type KbSectionMark = KbTurned['sections'][number]['mark'];

export const createKnowledgeApi = (deps: ApiDeps) => {
  const call = async <T>(method: 'GET' | 'POST', path: string, schema: v.GenericSchema<unknown, T>, body?: unknown): Promise<T> => {
    const init: RequestInit = { method, credentials: 'same-origin' };
    if (body !== undefined) {
      init.body = JSON.stringify(body);
      init.headers = { 'Content-Type': 'application/json' };
    }
    let res: Response;
    try {
      res = await deps.fetch(path, init);
    } catch {
      throw new ApiError(0, 'network');
    }
    const parsed = (await res.json().catch(() => undefined)) as unknown;
    if (!res.ok) {
      const err = parsed as { error?: unknown } | undefined;
      if (res.status === 401) deps.onUnauthorized();
      throw new ApiError(res.status, typeof err?.error === 'string' ? err.error : `http_${res.status}`);
    }
    const output = v.safeParse(schema, parsed);
    if (!output.success) throw new ApiError(res.status, 'bad_response');
    return output.output as T;
  };
  return {
    sectors: (parent?: string) =>
      call('GET', parent === undefined ? '/api/kb/sectors' : `/api/kb/sectors?parent=${encodeURIComponent(parent)}`, Sectors),
    sector: (id: string) => call('GET', `/api/kb/sector?id=${encodeURIComponent(id)}`, Sector),
    finding: (id: string) => call('GET', `/api/kb/findings/${id}`, Finding),
    review: () => call('GET', '/api/kb/review', Review),
    accept: (id: string) => call('POST', `/api/kb/findings/${id}/accept`, Decision, {}),
    reject: (id: string) => call('POST', `/api/kb/findings/${id}/reject`, Decision, {}),
    turned: (material: string) => call('GET', `/api/kb/turned?material=${encodeURIComponent(material)}`, Turned),
    materials: () => call('GET', '/api/materials', Materials),
    open: (id: string) => call('POST', '/api/open', Open, { id }),
  };
};

export type KnowledgeApi = ReturnType<typeof createKnowledgeApi>;

/** The query keys of the knowledge pages; a decision invalidates the whole prefix (FR-KBUI-8). */
export const KNOWLEDGE_KEY = ['kb', 'knowledge'] as const;

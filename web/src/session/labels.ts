// WEB-SESSION FR-SESSION-1: a concept id shows the label GET /api/learner/state gives it, else the id itself.
export interface StateBody {
  concepts?: { concept: string; label: string }[];
}

export const conceptLabel = (state: StateBody | null | undefined, id: string): string =>
  state?.concepts?.find((c) => c.concept === id)?.label ?? id;

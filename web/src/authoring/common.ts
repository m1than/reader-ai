// Pure helpers of the review screens (WEB-AUTHORING): the stale rule, the g2_state mapping, the error code of a failed
// request, the money format and the focus return of a confirm dialog. No copy here: the screens take it from messages.
import { useEffect, useRef, type RefObject } from 'react';
import { ApiError } from '../app/api';
import type { Member, Proposal } from './api';

/** The error code of a failed request: the server's `error`, `network` for no answer, `unknown` otherwise. */
export const codeOf = (e: unknown): string => (e instanceof ApiError ? e.code : 'unknown');

/** SRV-PIPELINE FR-PIPELINE-36's `g2_state` values the screen maps; any other value (or none) is read as null. */
export const G2_STATES = ['waiting', 'not_publishable', 'stale', 'published'] as const;
export type G2State = (typeof G2_STATES)[number];
export const g2Of = (state: string | null | undefined): G2State | null =>
  (G2_STATES as readonly string[]).includes(state ?? '') ? (state as G2State) : null;

/** WEB-AUTHORING FR-AUTHORING-2: a proposal is stale when the union of its sectors' lesson ids differs, as a set, from
 * the membership's plan_lesson_ids (the comparison approve makes, gates.py:268-269). */
export const isStale = (p: Proposal, members: readonly Member[]): boolean => {
  const union = new Set(p.sectors.flatMap((s) => s.lessons));
  const current = new Set(members.map((m) => m.plan_lesson_id));
  if (union.size !== current.size) return true;
  for (const id of union) if (!current.has(id)) return true;
  return false;
};

/** A cost in dollars in the page locale (FR-AUTHORING-13: Intl, never a hand-built string). */
export const usd = (cost: string, locale: string): string => {
  const n = Number(cost);
  return new Intl.NumberFormat(locale, { style: 'currency', currency: 'USD' }).format(Number.isFinite(n) ? n : 0);
};

/** WCAG 2.4.3: when a confirm dialog closes, focus returns to the control that opened it. */
export const useReturnFocus = (open: boolean, control: RefObject<HTMLElement | null>): void => {
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open) control.current?.focus();
    wasOpen.current = open;
  }, [open, control]);
};

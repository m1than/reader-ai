// Pure helpers of the tutor bench's goal steps (owner.slice.ts: tutor-bench-goal, tutor-bench, tutor-bench-restore).
// No Playwright import, so they can be checked without a running stack. Hashes and ids only: no goal text is logged.
import { createHash } from 'node:crypto';

export const APPROVE_FILE = 'approve-goal.json';
export const RESTORE_FILE = 'restore-goal.json';
// One stamp for the run file (tutor-bench-<stamp>.json) and its sidecar (goal-sidecar-<stamp>.json): YYYYMMDDTHHMMSSmmmZ,
// i.e. the ISO time with the hyphens, colons and dot removed. The sidecar pattern below matches exactly this.
export const runStamp = (date: Date): string => date.toISOString().replace(/[-:.]/g, '');
export const STAMP = /^\d{8}T\d+Z$/;
export const SIDECAR_FILE = /^goal-sidecar-\d{8}T\d+Z\.json$/;
export const REFUSED_FILE = /^restore-refused-\d{8}T\d+Z\.json$/;
export const sidecarName = (stamp: string): string => `goal-sidecar-${stamp}.json`;
export const refusedName = (stamp: string): string => `restore-refused-${stamp}.json`;

export type GoalVersionRow = { version: number; source: string };
// GET /api/goal (goal/routes.py page): the fields the bench reads.
export type GoalPage = {
  course_id: string;
  current: { version: number; statement: string; consent?: { tutor: boolean } } | null;
  draft: unknown;
  reask: unknown;
  versions: GoalVersionRow[];
};
// approve-goal.json, written by the approve step only after its POST and GET succeed.
export type ApproveRecord = {
  course_id: string; version: number; goal_file_sha256: string; statement_sha256: string; at: string;
};
export type Verdict = { ok: true } | { ok: false; refused: string };

export const isOpen = (v: unknown): boolean => v !== null && v !== undefined;
const refuse = (refused: string): Verdict => ({ ok: false, refused });

export const sha256Hex = (data: string | Uint8Array): string => createHash('sha256').update(data).digest('hex');
// The server trims a required statement (goal/store.py clean), so the hash is of the trimmed text.
export const statementSha = (statement: string): string => sha256Hex(statement.trim());

// The UTC-day guard (owner decision C4): one run stays on the UTC date of its header, so its spend stays in one daily cap.
export const utcDayOpen = (headerDate: string, now: Date): boolean => now.toISOString().slice(0, 10) === headerDate;

// Step 1's precondition: no goal versions, no draft, no re-ask (delete_goal_data also removes goal_reasks rows).
export function goalPrecondition(goal: GoalPage): string | null {
  if (goal.versions.length === 0 && !isOpen(goal.draft) && !isOpen(goal.reask)) return null;
  return `goal_precondition: versions=${goal.versions.length} draft=${isOpen(goal.draft)} reask=${isOpen(goal.reask)}`;
}

// The bench's check before any ask: off = no goal versions; all = the approved synthetic version is current.
export function framingPrecondition(framing: 'off' | 'all', goal: GoalPage, approve: ApproveRecord | null): string | null {
  if (framing === 'off') {
    return goal.versions.length === 0 ? null : `framing_precondition: off needs no goal versions (versions=${goal.versions.length})`;
  }
  if (approve === null || approve.course_id !== goal.course_id || goal.current === null
    || goal.current.version !== approve.version) {
    return 'framing_precondition: all needs the approved synthetic goal as the current version';
  }
  return null;
}

// The restore guard (C6): delete only when the course holds exactly the synthetic goal this bench approved.
// Any other state is refused, and a refusal deletes nothing.
export function restoreGuard(approve: ApproveRecord | null, courseId: string, goal: GoalPage): Verdict {
  if (approve === null) return refuse('no_approve_record');
  if (approve.course_id !== courseId || goal.course_id !== courseId) return refuse('course_mismatch');
  if (goal.versions.length !== 1) return refuse('versions_not_one');
  const only = goal.versions[0]!;
  if (only.version !== approve.version) return refuse('version_mismatch');
  if (only.source !== 'edit') return refuse('source_not_edit');
  if (isOpen(goal.draft)) return refuse('draft_open');
  if (isOpen(goal.reask)) return refuse('reask_open');
  if (goal.current === null || goal.current.version !== approve.version) return refuse('version_mismatch');
  if (statementSha(goal.current.statement) !== approve.statement_sha256) return refuse('statement_differs');
  return { ok: true };
}

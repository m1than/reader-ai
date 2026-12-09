// Unit cases for e2e/web/live/bench-goal.ts (unit 08b), kept as the M3 spike's check. dryrun.py runs it:
// node --experimental-strip-types --test spikes/goal-tutor-bench/bench_goal_check.mts
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  utcDayOpen, SIDECAR_FILE, REFUSED_FILE, STAMP, APPROVE_FILE, RESTORE_FILE, statementSha, sidecarName, refusedName, runStamp,
  goalPrecondition, restoreGuard, framingPrecondition, type GoalPage, type ApproveRecord,
} from '../../e2e/web/live/bench-goal.ts';

const COURSE = '11111111-1111-4111-8111-111111111111';
const STATEMENT = 'Разобраться в устройстве блокчейна.';
const approve = (over: Partial<ApproveRecord> = {}): ApproveRecord => ({
  course_id: COURSE, version: 1, goal_file_sha256: 'a'.repeat(64),
  statement_sha256: statementSha(STATEMENT), at: '2026-12-09T10:00:00.000Z', ...over,
});
const goal = (over: Partial<GoalPage> = {}): GoalPage => ({
  course_id: COURSE,
  current: { version: 1, statement: STATEMENT },
  draft: null, reask: null,
  versions: [{ version: 1, source: 'edit' }],
  ...over,
});

test('UTC guard: same UTC date is open, the next UTC midnight closes it', () => {
  assert.equal(utcDayOpen('2026-12-09', new Date('2026-12-09T23:59:59.999Z')), true);
  assert.equal(utcDayOpen('2026-12-09', new Date('2026-12-10T00:00:00.000Z')), false);
  assert.equal(utcDayOpen('2026-12-09', new Date('2026-12-08T23:59:59.999Z')), false);
});

test('file names: the stamp from a real date fills the sidecar pattern (the review C blocker)', () => {
  const stamp = runStamp(new Date('2026-12-10T08:15:30.123Z'));
  assert.equal(stamp, '20261210T081530123Z');
  assert.equal(STAMP.test(stamp), true);
  assert.equal(SIDECAR_FILE.test(sidecarName(stamp)), true);
  assert.equal(REFUSED_FILE.test(refusedName(stamp)), true);
  assert.equal(SIDECAR_FILE.test(refusedName(stamp)), false);
  // the pre-fix stamp (hyphens kept) must not match
  assert.equal(SIDECAR_FILE.test('goal-sidecar-2026-12-10T081530123Z.json'), false);
  assert.equal(SIDECAR_FILE.test('goal-sidecar-20261209T101112Z.json'), true);
  assert.equal(SIDECAR_FILE.test('goal-sidecar-2026-12-09.json'), false);
  assert.equal(SIDECAR_FILE.test(`tutor-bench-${stamp}.json`), false);
  assert.equal(SIDECAR_FILE.test(APPROVE_FILE), false);
  assert.equal(SIDECAR_FILE.test(RESTORE_FILE), false);
  assert.equal(REFUSED_FILE.test(RESTORE_FILE), false);
  assert.equal(APPROVE_FILE, 'approve-goal.json');
  assert.equal(RESTORE_FILE, 'restore-goal.json');
});

test('precondition: empty export, no draft, no re-ask passes; anything open is named', () => {
  assert.equal(goalPrecondition(goal({ versions: [], current: null })), null);
  assert.match(goalPrecondition(goal({ versions: [], current: null, draft: { intake_id: 'x', phase: 'p' } }))!, /draft=true/);
  assert.match(goalPrecondition(goal({ versions: [], current: null, reask: { id: 'x', trigger: 't' } }))!, /reask=true/);
  assert.match(goalPrecondition(goal())!, /versions=1/);
});

test('restore guard: the synthetic goal alone passes', () => {
  assert.deepEqual(restoreGuard(approve(), COURSE, goal()), { ok: true });
});

test('restore guard refuses each case, and names it', () => {
  const cases: [string, ApproveRecord | null, GoalPage][] = [
    ['no_approve_record', null, goal()],
    ['course_mismatch', approve({ course_id: '22222222-2222-4222-8222-222222222222' }), goal()],
    ['versions_not_one', approve(), goal({ versions: [{ version: 1, source: 'edit' }, { version: 2, source: 'edit' }] })],
    ['versions_not_one', approve(), goal({ versions: [], current: null })],
    ['version_mismatch', approve({ version: 2 }), goal()],
    ['source_not_edit', approve(), goal({ versions: [{ version: 1, source: 'intake' }] })],
    ['draft_open', approve(), goal({ draft: { intake_id: 'x', phase: 'p' } })],
    ['reask_open', approve(), goal({ reask: { id: 'x', trigger: 't' } })],
    ['version_mismatch', approve(), goal({ current: null })],
    ['statement_differs', approve(), goal({ current: { version: 1, statement: 'Other goal.' } })],
  ];
  for (const [refused, a, g] of cases) {
    assert.deepEqual(restoreGuard(a, COURSE, g), { ok: false, refused }, refused);
  }
});

test('statement hash: trimmed, as the server stores a required statement', () => {
  assert.equal(statementSha('  x  '), statementSha('x'));
  assert.notEqual(statementSha('x'), statementSha('y'));
  assert.equal(statementSha('x').length, 64);
});

test('framing precondition: off needs no versions; all needs the approved version as current', () => {
  assert.equal(framingPrecondition('off', goal({ versions: [], current: null }), null), null);
  assert.notEqual(framingPrecondition('off', goal(), null), null);
  assert.equal(framingPrecondition('all', goal(), approve()), null);
  assert.notEqual(framingPrecondition('all', goal(), null), null);
  assert.notEqual(framingPrecondition('all', goal({ current: null, versions: [] }), approve()), null);
  assert.notEqual(framingPrecondition('all', goal(), approve({ course_id: '22222222-2222-4222-8222-222222222222' })), null);
});

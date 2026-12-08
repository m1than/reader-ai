// @trace FR-SESSION-1
import { describe, expect, it } from 'vitest';
import { conceptLabel } from './labels';

// Red: conceptLabel(state, id) maps a canonical concept id to the label GET /api/learner/state gives for it.
const state = { concepts: [{ concept: 'quorum', label: 'Quorum' }] };

describe('concept labels (FR-SESSION-1)', () => {
  it('maps a concept id to its state label', () => {
    expect(conceptLabel(state, 'quorum')).toBe('Quorum');
  });

  it('shows the id itself when the state does not list the concept', () => {
    expect(conceptLabel(state, 'raft')).toBe('raft');
  });
});

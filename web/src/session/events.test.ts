// @trace FR-SESSION-3
import { describe, expect, it, vi } from 'vitest';
import { buildEvent, createPoster } from './events';

// Red: buildEvent(kind, fields) returns the body of FR-SESSION-3 for the kind; createPoster(api) posts one event per request.
const UUID4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

describe('learner events (FR-SESSION-3)', () => {
  it('sends one event per request, as {events: [event]}, and maps each result to its caller', async () => {
    // Green note 2026-12-08 (WEB-SESSION FR-SESSION-3, typing only): the mock takes its call argument.
    const api = { postEvents: vi.fn(async (_body: { events: unknown[] }) => ({ status: 200, body: { results: [{ id: 'x', status: 'inserted' }] } })) };
    const poster = createPoster({ api });
    await poster.post(buildEvent('recall_rating', { session_id: 's1', cell_id: 'r1', rating: 'good' }));
    expect(api.postEvents).toHaveBeenCalledTimes(1);
    expect(api.postEvents.mock.calls[0]![0]).toHaveProperty('events');
    expect(api.postEvents.mock.calls[0]![0].events).toHaveLength(1);
  });

  it('gives each client-id kind a version-4 id, created once per action', () => {
    const e = buildEvent('answer', { session_id: 's1', cell_id: 'c1', item_id: 'q1', response: 0, self_verdict: null });
    expect(e.id).toMatch(UUID4);
    expect(e).not.toHaveProperty('seq');
  });

  it('sends the keys of each kind and nothing else: serve_id only when the open body lists the item', () => {
    expect(buildEvent('answer', { session_id: 's1', cell_id: 'c1', item_id: 'q1', response: 0, serve_id: 'v1' })).toMatchObject({ serve_id: 'v1' });
    const without = buildEvent('answer', { session_id: 's1', cell_id: 'c1', item_id: 'q1', response: 0 });
    expect(without).not.toHaveProperty('serve_id');
    expect(buildEvent('recall_rating', { session_id: 's1', cell_id: 'r1', rating: 'good' })).toMatchObject({ item_id: 'r1' });
  });

  it('gives a diagram event no id', () => {
    const e = buildEvent('diagram_shown', { session_id: 's1', cell_id: 'c1', diagram_id: 'd1' });
    expect(e).not.toHaveProperty('id');
  });

  it('maps a refused code to its catalogue text', async () => {
    const api = { postEvents: vi.fn(async () => ({ status: 200, body: { results: [{ id: 'x', status: 'refused', code: 'item_unknown' }] } })) };
    const result = await createPoster({ api }).post(buildEvent('lab_run', { session_id: 's1', cell_id: 'l1' }));
    expect(result).toMatchObject({ status: 'refused', text: expect.stringContaining('item') });
  });
});

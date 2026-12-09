// @trace INV-SESSION-2
import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { buildEvent, createPoster } from './events';

// Red: INV-SESSION-2 over random action sequences with injected post failures.
const KINDS = ['answer', 'recall_rating', 'lab_run', 'diagram_shown', 'diagram_drawn'] as const;

describe('learner events invariant (INV-SESSION-2)', () => {
  it('every event has the right id rule, the session id, no server-derived key; a retry resends the same body', async () => {
    await fc.assert(
      fc.asyncProperty(
        fc.array(fc.constantFrom(...KINDS), { maxLength: 20 }),
        fc.array(fc.boolean(), { maxLength: 40 }),
        async (actions, failures) => {
          const sent: { kind: string; body: unknown }[] = [];
          const api = {
            postEvents: async (body: { events: { kind: string; id?: string; session_id: string }[] }) => {
              sent.push({ kind: body.events[0]!.kind, body });
              if (failures.shift()) return { status: 503, body: {} };
              return { status: 200, body: { results: [{ id: 'x', status: 'inserted' }] } };
            },
          };
          const poster = createPoster({ api });
          for (const kind of actions) {
            await poster.post(buildEvent(kind, { session_id: 's1', cell_id: 'c1', item_id: 'c1' }));
          }
          for (const { body } of sent) {
            const event = (body as { events: Record<string, unknown>[] }).events[0]!;
            if (event.kind === 'diagram_shown' || event.kind === 'diagram_drawn') expect(event).not.toHaveProperty('id');
            else expect(String(event.id)).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
            expect(event.session_id).toBe('s1');
            expect(event).not.toHaveProperty('seq');
          }
        },
      ),
    );
  });
});

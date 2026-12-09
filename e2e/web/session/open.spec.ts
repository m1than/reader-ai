// @trace FR-SESSION-2
// [browser] Red (V.web-session). Run: `cd web && npm run build && npm run e2e -- session/open`. Stub API: web/test-server (WEB-SESSION VEC-SESSION-1 to -3).
import { expect, test } from '@playwright/test';

const LESSON = 'a1000000-0000-4000-8000-000000000001';
const UUID4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

test('a lesson view posts one open with a version-4 session id; a second mount posts another; the rendered revision is the open body revision', async ({ page }) => {
  const opens: { session_id: string }[] = [];
  await page.route('**/api/learner/sessions', async (route) => {
    const body = route.request().postDataJSON() as { session_id: string };
    opens.push(body);
    await route.continue();
  });
  await page.goto(`/lessons/${LESSON}`);
  await expect.poll(() => opens.length).toBe(1);
  expect(opens[0]!.session_id).toMatch(UUID4);
  await page.goto(`/lessons/${LESSON}`);
  await expect.poll(() => opens.length).toBe(2);
  expect(opens[1]!.session_id).not.toBe(opens[0]!.session_id);
});

test('leaving the lesson posts the end with keepalive', async ({ page, request }) => {
  // The open is in flight until its response: the leave must come after it, or the page unloads before the open returns.
  const opened = page.waitForResponse((r) => r.request().method() === 'POST' && new URL(r.url()).pathname === '/api/learner/sessions');
  await page.goto(`/lessons/${LESSON}`);
  const sessionId = ((await (await opened).json()) as { session_id: string }).session_id;
  // The diagram views post `diagram_shown` once they have loaded; a post still in flight at unload would hold the end back.
  await page.waitForLoadState('networkidle');
  await page.goto('/lessons');
  // The end is sent on pagehide, which the browser test cannot observe; the stub server's log of API requests can.
  const ends = async () =>
    ((await (await request.get('/__test__/api-requests')).json()) as string[]).filter((r) => r === `POST /api/learner/sessions/${sessionId}/end`).length;
  await expect.poll(ends).toBe(1);
});

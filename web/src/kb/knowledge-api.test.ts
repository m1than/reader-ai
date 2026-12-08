// @trace FR-KBUI-12 FR-KBUI-6 FR-KBUI-7 FR-KBUI-8 FR-KBUI-9 FR-KBUI-5 INV-KBUI-5
// WEB-KB's client (web/src/kb/knowledge-api.ts): each new route's exact request, the valibot validation of every
// response shape of SRV-KB FR-KB-22, and FR-KBUI-12's codes. The route bodies are VEC-KBUI-2's fixture.
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '../app/api';
import { load } from '../app/testing/load';
import { fx } from './knowledge-testkit';

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

const client = async (reply: (url: string, init?: RequestInit) => Response) => {
  const mod = await load(() => import('./knowledge-api'));
  expect(mod.createKnowledgeApi, 'the client is exported').toBeTypeOf('function');
  const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => reply(String(input), init));
  const onUnauthorized = vi.fn();
  const api = mod.createKnowledgeApi({ fetch: fetch as unknown as typeof fetch, onUnauthorized });
  return { api, fetch, onUnauthorized, mod };
};

const MATERIAL = '3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b';
const FINDING = '1b2c3d4e-5f60-4a7b-8c9d-0e1f2a3b4c5d';

describe('the requests (FR-KBUI-5..9)', () => {
  it('sends each read as one GET with the documented path and query', async () => {
    const f = fx();
    const { api, fetch } = await client((url) => {
      if (url === '/api/kb/sectors') return json(200, f.sectors_top);
      if (url === '/api/kb/sectors?parent=bitcoin%2Fwallets') return json(200, f.sectors_children);
      if (url === '/api/kb/sector?id=2024') return json(200, f.sector_empty);
      if (url === `/api/kb/findings/${FINDING}`) return json(200, f.finding);
      if (url === '/api/kb/review') return json(200, f.review);
      if (url === `/api/kb/turned?material=${MATERIAL}`) return json(200, f.turned);
      if (url === '/api/materials') return json(200, f.materials);
      return json(404, { error: 'not_found' });
    });
    expect(api).toBeDefined();
    await api?.sectors();
    await api?.sectors('bitcoin/wallets');
    await api?.sector('2024');
    await api?.finding(FINDING);
    await api?.review();
    await api?.turned(MATERIAL);
    await api?.materials();
    expect(fetch.mock.calls.map((c) => [String(c[0]), c[1]?.method ?? 'GET'])).toEqual([
      ['/api/kb/sectors', 'GET'],
      ['/api/kb/sectors?parent=bitcoin%2Fwallets', 'GET'],
      ['/api/kb/sector?id=2024', 'GET'],
      [`/api/kb/findings/${FINDING}`, 'GET'],
      ['/api/kb/review', 'GET'],
      [`/api/kb/turned?material=${MATERIAL}`, 'GET'],
      ['/api/materials', 'GET'],
    ]);
  });

  it('percent-encodes a sector id once, so a slash stays inside the query value', async () => {
    const f = fx();
    const { api, fetch } = await client(() => json(200, f.sector));
    await api?.sector('bitcoin/wallets/hd');
    expect(String(fetch.mock.calls[0]?.[0])).toBe('/api/kb/sector?id=bitcoin%2Fwallets%2Fhd');
  });

  it('sends the two decisions as one POST each with the body {} and the open passage as {id} only', async () => {
    const f = fx();
    const { api, fetch } = await client((url) => {
      if (url.endsWith('/accept')) return json(200, f.accept);
      if (url.endsWith('/reject')) return json(200, f.reject);
      return json(200, f.open);
    });
    await api?.accept(FINDING);
    await api?.reject(FINDING);
    await api?.open('spn:x:p1:0-5');
    const calls = fetch.mock.calls as unknown as [string, RequestInit][];
    expect(calls.map(([url, init]) => [url, init.method, init.body])).toEqual([
      [`/api/kb/findings/${FINDING}/accept`, 'POST', '{}'],
      [`/api/kb/findings/${FINDING}/reject`, 'POST', '{}'],
      ['/api/open', 'POST', '{"id":"spn:x:p1:0-5"}'],
    ]);
  });
});

describe('the validation and the codes (FR-KBUI-12)', () => {
  it('accepts every route body of the fixture', async () => {
    const f = fx();
    const bodies: [string, unknown][] = [
      ['sectors', f.sectors_top],
      ['sectors', f.sectors_children],
      ['sector', f.sector],
      ['finding', f.finding],
      ['review', f.review],
      ['turned', f.turned],
      ['materials', f.materials],
      ['open', f.open],
    ];
    for (const [name, body] of bodies) {
      const { api } = await client(() => json(200, body));
      const call = { sectors: () => api?.sectors(), sector: () => api?.sector('a'), finding: () => api?.finding(FINDING), review: () => api?.review(), turned: () => api?.turned(MATERIAL), materials: () => api?.materials(), open: () => api?.open('x') }[name];
      await expect(call?.()).resolves.toBeDefined();
    }
  });

  it('refuses an unknown mark, kind, state or link type as bad_response, never as server text', async () => {
    const f = fx();
    const badMark = structuredClone(f.turned);
    badMark.sections[0].mark = 'mystery <b>x</b>';
    const { api } = await client(() => json(200, badMark));
    await expect(api?.turned(MATERIAL)).rejects.toMatchObject({ code: 'bad_response' });
    const badKind = structuredClone(f.finding);
    badKind.kind = 'hunch';
    const second = await client(() => json(200, badKind));
    await expect(second.api?.finding(FINDING)).rejects.toMatchObject({ code: 'bad_response' });
    const badLink = structuredClone(f.finding);
    badLink.links[0].type = 'cites';
    const third = await client(() => json(200, badLink));
    await expect(third.api?.finding(FINDING)).rejects.toMatchObject({ code: 'bad_response' });
  });

  it('refuses a finding id that is not a canonical UUID, wherever it appears (INV-KBUI-5)', async () => {
    const f = fx();
    const upper = structuredClone(f.review);
    upper.proposed[0].id = FINDING.toUpperCase();
    const first = await client(() => json(200, upper));
    await expect(first.api?.review()).rejects.toMatchObject({ code: 'bad_response' });
    const link = structuredClone(f.finding);
    link.links[0].other.finding = 'not-an-id/../x';
    const second = await client(() => json(200, link));
    await expect(second.api?.finding(FINDING)).rejects.toMatchObject({ code: 'bad_response' });
    const superseded = structuredClone(f.finding);
    superseded.superseded_by = ['{' + FINDING + '}'];
    const third = await client(() => json(200, superseded));
    await expect(third.api?.finding(FINDING)).rejects.toMatchObject({ code: 'bad_response' });
  });

  it('maps the error bodies to their codes, a 401 to the shell hook, and a network failure to status 0', async () => {
    const f = fx();
    const notFound = await client(() => json(404, f.errors.sector_not_found.body));
    await expect(notFound.api?.sector('a')).rejects.toBeInstanceOf(ApiError);
    await expect(notFound.api?.sector('a')).rejects.toMatchObject({ status: 404, code: 'sector_not_found' });
    const conflict = await client(() => json(409, f.errors.finding_decided.body));
    await expect(conflict.api?.accept(FINDING)).rejects.toMatchObject({ status: 409, code: 'finding_decided' });
    const unauth = await client(() => json(401, f.errors.unauthenticated.body));
    await expect(unauth.api?.review()).rejects.toMatchObject({ status: 401 });
    expect(unauth.onUnauthorized).toHaveBeenCalledTimes(1);
    const broken = await client(() => {
      throw new TypeError('network down');
    });
    await expect(broken.api?.review()).rejects.toMatchObject({ status: 0, code: 'network' });
  });
});

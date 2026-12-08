// @trace FR-KBUI-14 INV-KBUI-4
// WEB-KB's language (FR-KBUI-14, WEB-UI FR-UI-30 and FR-UI-32): the Russian rendering of the pages, the plural forms,
// one test per mapped enum, the `lang` of book and model text and `bdi` inside sentences, a text-node walk of the
// Russian pages, and INV-KBUI-4: knowledge-base text only as text, with no storage and no console call.
import { cleanup, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fx, json, mount, pageOf, type Reply } from './knowledge-testkit';

afterEach(() => {
  cleanup();
  localStorage.removeItem('reader-ai.locale');
  vi.restoreAllMocks();
});

const FINDING = '1b2c3d4e-5f60-4a7b-8c9d-0e1f2a3b4c5d';
const CYRILLIC = /\p{Script=Cyrillic}/u;
const findingPage = () => pageOf(() => import('./FindingPage'), 'FindingPage');
const sectorPage = () => pageOf(() => import('./SectorPage'), 'SectorPage');
const sectorsPage = () => pageOf(() => import('./SectorsPage'), 'SectorsPage');
const bookPage = () => pageOf(() => import('./BookPages'), 'BookPage');
const findingRoute = (body: unknown): Record<string, Reply> => ({ [`GET /api/kb/findings/${FINDING}`]: () => json(200, body) });
const withKind = (kind: string) => ({ ...fx().finding, kind });
const withState = (state: string) => ({ ...fx().finding, state });

/**
 * Chrome text of the Russian page with no Cyrillic letter, other than the declared exceptions (FR-KBUI-14). Text inside
 * an element with its own `lang` is book, model or learner content (sector titles, finding bodies), not chrome.
 */
const untranslated = (root: HTMLElement): string[] => {
  const exceptions = [
    /^[\p{P}\p{S}\s\d]+$/u, // numbers, punctuation and symbols
    /^[a-z0-9][a-z0-9:._/#…-]*$/, // ids, locators (with their `#n` ordinal), codes (fixed text as received)
    /^[0-9a-f]{8}-[0-9a-f-]+…?$/, // uuid, shortened
  ];
  const out: string[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const text = (node.textContent ?? '').trim();
    if (!/\p{L}/u.test(text) || CYRILLIC.test(text)) continue;
    // Only content with its own language inside the page is exempt; <html lang> is the shell's and exempts nothing.
    if (node.parentElement?.closest('main [lang]')) continue;
    if (exceptions.some((r) => r.test(text))) continue;
    out.push(text);
  }
  return out;
};

describe('the Russian pages (FR-KBUI-14)', () => {
  it('translates the headings and the words of a sector page and keeps ids and locators unchanged', async () => {
    await mount(await sectorPage(), { id: 'bitcoin/wallets/hd' }, { 'GET /api/kb/sector?id=bitcoin%2Fwallets%2Fhd': () => json(200, fx().sector) }, 'owner', { ru: true });
    expect(await screen.findByRole('heading', { level: 2, name: 'Находки' })).toBeTruthy();
    expect(screen.getByText('Из вашего плана курса')).toBeTruthy();
    expect(screen.getByText('bitcoin/wallets/hd', { selector: 'code' })).toBeTruthy();
    expect(screen.getByText('Карта знаний')).toBeTruthy();
  });

  it.each([
    [1, '1 подраздел'],
    [2, '2 подраздела'],
    [5, '5 подразделов'],
    [21, '21 подраздел'],
  ])('uses the Russian plural form for %i subsections', async (n, words) => {
    const sectors = [{ id: 'a', title: 'A', origin: 'user', children: n, findings: 0 }];
    await mount(await sectorsPage(), {}, { 'GET /api/kb/sectors': () => json(200, { sectors }) }, 'owner', { ru: true });
    expect(await screen.findByText(words)).toBeTruthy();
  });

  it.each([
    [1, '1 находка'],
    [2, '2 находки'],
    [5, '5 находок'],
    [21, '21 находка'],
  ])('uses the Russian plural form for %i findings', async (n, words) => {
    const sectors = [{ id: 'a', title: 'A', origin: 'user', children: 0, findings: n }];
    await mount(await sectorsPage(), {}, { 'GET /api/kb/sectors': () => json(200, { sectors }) }, 'owner', { ru: true });
    expect(await screen.findByText(words)).toBeTruthy();
  });

  it.each([
    ['conclusion', 'Вывод'],
    ['tradeoff', 'Компромисс'],
    ['decision', 'Решение'],
    ['measurement', 'Измерение'],
    ['definition', 'Определение'],
    ['erratum', 'Поправка'],
    ['open_question', 'Открытый вопрос'],
  ])('maps the kind %s to one word', async (kind, word) => {
    await mount(await findingPage(), { findingId: FINDING }, findingRoute(withKind(kind)), 'owner', { ru: true });
    expect(await screen.findByRole('heading', { level: 1, name: word })).toBeTruthy();
  });

  it.each([
    ['proposed', 'Ждёт проверки'],
    ['active', 'Действует'],
    ['superseded', 'Заменено'],
    ['orphaned', 'Без опоры'],
    ['rejected', 'Отклонено'],
  ])('maps the state %s to one word', async (state, word) => {
    await mount(await findingPage(), { findingId: FINDING }, findingRoute(withState(state)), 'owner', { ru: true });
    expect(await screen.findByText(word)).toBeTruthy();
  });

  it.each([
    ['taxonomy', 'Из вашего плана курса'],
    ['finding', 'Из ваших находок'],
    ['user', 'Добавлено вами'],
  ])('maps the origin %s to one phrase', async (origin, phrase) => {
    await mount(await sectorPage(), { id: 'x' }, { 'GET /api/kb/sector?id=x': () => json(200, { ...fx().sector_empty, id: 'x', origin }) }, 'owner', { ru: true });
    expect(await screen.findByText(phrase)).toBeTruthy();
  });

  it.each([
    ['learner', 'Записано вами'],
    ['agent', 'Записано агентом'],
  ])('maps the author %s to one phrase', async (author, phrase) => {
    await mount(await findingPage(), { findingId: FINDING }, findingRoute({ ...fx().finding, author }), 'owner', { ru: true });
    expect(await screen.findByText(phrase)).toBeTruthy();
  });

  it.each([
    ['no_findings', 'Пока ничего'],
    ['no_concepts', 'Нужно добавить понятия'],
    ['skim', 'Уже известно: просмотрите'],
    ['prerequisite', 'Сначала прочтите другой раздел'],
    ['read', 'Читать подробно'],
  ])('maps the mark %s to one phrase', async (mark, phrase) => {
    const body = { ...fx().turned, sections: [{ ...fx().turned.sections[0], mark }] };
    await mount(await bookPage(), { material: fx().material }, { [`GET /api/kb/turned?material=${fx().material}`]: () => json(200, body) }, 'owner', { ru: true });
    expect((await screen.findAllByText(phrase)).length).toBeGreaterThan(0);
  });

  it.each([
    ['supports', 'out', 'Подтверждает'],
    ['contradicts', 'out', 'Противоречит'],
    ['supersedes', 'out', 'Заменяет'],
    ['depends_on', 'out', 'Опирается на'],
    ['supports', 'in', 'Подтверждено'],
    ['contradicts', 'in', 'Опровергнуто'],
    ['depends_on', 'in', 'Нужно для'],
  ])('maps the link %s with direction %s to one heading', async (type, direction, heading) => {
    const body = { ...fx().finding, links: [{ id: 'aaaaaaaa-0000-4000-8000-000000000009', type, direction, other: { finding: '2c3d4e5f-6071-4b8c-9d0e-1f2a3b4c5d6e' } }] };
    await mount(await findingPage(), { findingId: FINDING }, findingRoute(body), 'owner', { ru: true });
    expect(await screen.findByRole('heading', { level: 3, name: heading })).toBeTruthy();
  });

  it('pluralises nothing else and walks clean: no node without a Cyrillic letter but the declared exceptions', async () => {
    await mount(await findingPage(), { findingId: FINDING }, findingRoute(fx().finding), 'owner', { ru: true });
    await screen.findByRole('heading', { level: 1, name: 'Определение' });
    expect(untranslated(document.querySelector('main#content') as HTMLElement)).toEqual([]);
    cleanup();
    await mount(await sectorsPage(), {}, { 'GET /api/kb/sectors': () => json(200, fx().sectors_top) }, 'owner', { ru: true });
    await screen.findByRole('list', { name: 'Разделы' });
    expect(untranslated(document.querySelector('main#content') as HTMLElement)).toEqual([]);
  });
});

describe('the walk itself (FR-KBUI-14)', () => {
  it('reports an English string left in the Russian chrome, and exempts only content with its own lang inside main', () => {
    const page = document.createElement('main');
    page.id = 'content';
    page.innerHTML = '<p>Loading sectors</p><p lang="en">Bitcoin</p>';
    document.body.appendChild(page);
    expect(untranslated(page)).toEqual(['Loading sectors']);
    page.remove();
  });
});

describe('the language of text (FR-KBUI-14)', () => {
  it('marks a Cyrillic body in an English interface lang="ru", and leaves the chrome without a lang', async () => {
    await mount(await findingPage(), { findingId: FINDING }, findingRoute(fx().finding));
    const body = await screen.findByText(fx().finding.body);
    expect(body.getAttribute('lang')).toBe('ru');
    expect(screen.getByRole('heading', { level: 1, name: 'Definition' }).closest('[lang]')).toBe(document.documentElement);
  });

  it('marks an English title in a Russian interface lang="en", and the Russian chrome around it without a lang', async () => {
    await mount(await sectorsPage(), {}, { 'GET /api/kb/sectors': () => json(200, fx().sectors_top) }, 'owner', { ru: true });
    const title = await screen.findByText('Bitcoin');
    expect(title.getAttribute('lang')).toBe('en');
    expect(screen.getByRole('heading', { level: 1, name: 'Ваша карта знаний' }).closest('[lang]')).toBe(document.documentElement);
  });

  it('puts a title with U+202E inside a bdi where it sits in a sentence (the Open link)', async () => {
    const title = fx().sectors_top.sectors[2].title as string;
    await mount(await sectorsPage(), {}, { 'GET /api/kb/sectors': () => json(200, fx().sectors_top) });
    const link = await screen.findByRole('link', { name: `Open ${title}` });
    expect(link.querySelector('bdi')?.textContent).toBe(title);
  });
});

describe('INV-KBUI-4: text only', () => {
  it('renders a body holding <b>x</b> and U+202E as text, and records no storage write and no console call', async () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem');
    const log = vi.spyOn(console, 'log');
    const warn = vi.spyOn(console, 'warn');
    const error = vi.spyOn(console, 'error');
    const hostile = '<b>x</b> ‮evil';
    await mount(await findingPage(), { findingId: FINDING }, findingRoute({ ...fx().finding, body: hostile }));
    expect(await screen.findByText(hostile)).toBeTruthy();
    expect(document.querySelector('main#content b')).toBeNull();
    expect(setItem).not.toHaveBeenCalled();
    expect(log).not.toHaveBeenCalled();
    expect(warn).not.toHaveBeenCalled();
    expect(error).not.toHaveBeenCalled();
  });
});

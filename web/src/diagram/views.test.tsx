// @trace FR-DIAGRAM-12 FR-DIAGRAM-16
// The views of ADR-0047 Decision 5: each role's elements and locks; completion's "?" labels, a field per blank label
// and the keyboard form, an edit of a canvas label restored; completion with an empty blank is worked; none opens
// worked; Check shows the reference and the counts; the label comparison; in completion and draw the keyboard form
// leaves shown edges out and never removes one; B → A against a hidden A contrasts B counts 0, 0, 0.
import './testing';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { DiagramView } from './DiagramView';
import type { Post } from './events';
import { type DiagramSpec } from './spec';
import { type Fake, fakes } from './testing-canvas';
import { spec } from './testing';

vi.mock('./Canvas', () => import('./testing-canvas'));

const post: Post = async () => new Response(null, { status: 204 });
const mount = async (s: DiagramSpec, role: 'worked' | 'completion' | 'draw' | 'none', lang: 'en' | 'ru' = 'en') => {
  const view = render(<DiagramView spec={s} role={role} lang={lang} cellId="c" sessionId={null} post={post} />);
  return view;
};
const fakeOf = async (s: DiagramSpec, role: string): Promise<Fake> => {
  await waitFor(() => expect(fakes.find((f) => f.props.spec === s && f.props.role === role)).toBeDefined(), { timeout: 10_000 });
  return fakes.find((f) => f.props.spec === s && f.props.role === role) as Fake;
};
const addPair = (from: string, to: string, root: HTMLElement = document.body) => {
  const [a, b] = within(root).getAllByRole('combobox');
  fireEvent.change(a!, { target: { value: from } });
  fireEvent.change(b!, { target: { value: to } });
  fireEvent.click(within(root).getByRole('button', { name: 'Add arrow' }));
};

describe('accessibility (FR-DIAGRAM-16)', () => {
  it('names the canvas container, carries the course language and puts the text equivalent in a collapsed disclosure', async () => {
    const s = spec('completion-ru');
    const { container } = await mount(s, 'worked', 'ru');
    await fakeOf(s, 'worked');
    const box = container.querySelector('[data-diagram-canvas]');
    expect(box?.getAttribute('role')).toBe('group');
    expect(box?.getAttribute('aria-label')).toBe('Diagram: Море, Облако, Осадки, …');
    expect(box?.getAttribute('lang')).toBe('ru');
    const details = container.querySelector('details.diagram-text') as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(details.querySelector('summary')?.textContent).toBe('Diagram as text');
    expect(details.querySelector('pre')?.getAttribute('lang')).toBe('ru');
  });

  it('offers the keyboard form for a draw view and labels as text fields in completion', async () => {
    const s = spec('completion-ru');
    const { container } = await mount(s, 'completion', 'ru');
    await fakeOf(s, 'completion');
    expect(within(container).getByRole('textbox')).toBeTruthy();
    expect(within(container).getAllByRole('combobox')).toHaveLength(2);
  });
});

describe('roles (FR-DIAGRAM-12)', () => {
  it('worked: every element locked, view mode, no controls', async () => {
    const s = spec('worked-en');
    await mount(s, 'worked');
    const f = await fakeOf(s, 'worked');
    expect(f.elements.filter((e) => e.type !== 'text').every((e) => e.locked === true)).toBe(true);
    expect(screen.queryByRole('button', { name: 'Check' })).toBeNull();
    expect(document.querySelector('[data-diagram-canvas]')?.getAttribute('data-diagram-canvas')).toBe('view');
  });

  it('completion: "?" on blank nodes, a field per blank label named by its neighbours, the form; a canvas label edit is restored', async () => {
    const s = spec('completion-ru');
    await mount(s, 'completion', 'ru');
    const f = await fakeOf(s, 'completion');
    const label = f.elements.find((e) => e.type === 'text' && e.containerId === `${s.id}/rain`);
    expect(label?.text).toBe('?');
    // Named by the shown edges only (rain → river is the blank edge), and the form names the blank node "?".
    expect(screen.getByLabelText('Missing label next to Облако')).toBeTruthy();
    const options = screen.getAllByRole('option').map((o) => o.textContent);
    expect(options).not.toContain('Осадки');
    expect(options).toContain('?');
    expect(document.body.textContent).not.toContain('Осадки');
    expect(screen.getByRole('group', { name: 'Arrows by keyboard' })).toBeTruthy();
    const before = document.querySelector('[data-diagram-canvas]')?.getAttribute('data-guard-updates');
    act(() => f.draw(f.elements.map((e) => (e.id === label?.id ? { ...e, text: 'Дождь', originalText: 'Дождь' } : e))));
    expect(f.elements.find((e) => e.id === label?.id)?.text).toBe('?');
    expect(document.querySelector('[data-diagram-canvas]')?.getAttribute('data-guard-updates')).toBe(String(Number(before) + 1));
  });

  it('completion with an empty blank is the worked view; none opens the worked view', async () => {
    const w = spec('worked-en');
    await mount(w, 'completion');
    await fakeOf(w, 'worked');
    const d = spec('draw-en');
    await mount(d, 'none');
    expect(fakes.some((f) => f.props.spec === d)).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: 'Show diagram' }));
    await fakeOf(d, 'worked');
  });

  it('draw: given nodes, no edges; Check shows the reference and the counts over every edge', async () => {
    const s = spec('draw-en');
    const { container } = await mount(s, 'draw');
    const f = await fakeOf(s, 'draw');
    expect(f.elements.some((e) => e.type === 'arrow')).toBe(false);
    addPair('sets', 'pairs', container);
    addPair('rel', 'pairs', container);
    fireEvent.click(within(container).getByRole('button', { name: 'Check' }));
    expect(await within(container).findByText('2 missing, 1 reversed, 0 extra')).toBeTruthy();
    expect(within(container).getByRole('region', { name: 'Reference diagram' })).toBeTruthy();
  });

  it('compares a typed label after trimming and NFC normalisation, for display only', async () => {
    const s = spec('completion-ru');
    const { container } = await mount(s, 'completion', 'ru');
    await fakeOf(s, 'completion');
    fireEvent.change(within(container).getByLabelText(/Missing label/), { target: { value: '  Осадки ' } });
    fireEvent.click(within(container).getByRole('button', { name: 'Check' }));
    expect(await within(container).findByText('Correct: Осадки')).toBeTruthy();
    const decomposed = spec('completion-ru');
    const nfd = { ...decomposed, nodes: decomposed.nodes.map((n) => (n.id === 'rain' ? { ...n, label: 'Café' } : n)) };
    const v2 = render(<DiagramView spec={nfd} role="completion" lang="en" cellId="c2" sessionId={null} post={post} />);
    await fakeOf(nfd, 'completion');
    fireEvent.change(within(v2.container).getByLabelText(/Missing label/), { target: { value: 'Café' } });
    fireEvent.click(within(v2.container).getByRole('button', { name: 'Check' }));
    expect(await within(v2.container).findByText('Correct: Café')).toBeTruthy();
  });

  it('in completion the form lists only the learner\'s arrows and its removal never removes a shown edge', async () => {
    const s = spec('completion-ru');
    const { container } = await mount(s, 'completion', 'ru');
    const f = await fakeOf(s, 'completion');
    expect(within(container).getByText('No arrows yet.')).toBeTruthy();
    addPair('sea', 'cloud', container);
    const list = within(container).getByRole('list');
    expect(within(list).getAllByRole('listitem')).toHaveLength(1);
    fireEvent.click(within(list).getByRole('button', { name: /Remove Море → Облако/ }));
    expect(f.elements.find((e) => e.id === `${s.id}/e1`)?.isDeleted ?? false).toBe(false);
    expect(f.elements.filter((e) => e.type === 'arrow' && e.isDeleted !== true && !e.id.startsWith(s.id))).toHaveLength(0);
  });

  it('Check of B → A against a hidden A contrasts B shows 0 missing, 0 reversed, 0 extra', async () => {
    const s: DiagramSpec = {
      id: 'dia:contrast',
      nodes: [{ id: 'a', label: 'A' }, { id: 'b', label: 'B' }],
      edges: [{ id: 'e1', from: 'a', to: 'b', rel: 'contrasts', cite: `spn:${'0123456789abcdef'.repeat(4)}:p1:0-10` }],
    };
    const { container } = await mount(s, 'draw');
    await fakeOf(s, 'draw');
    addPair('b', 'a', container);
    fireEvent.click(within(container).getByRole('button', { name: 'Check' }));
    expect(await within(container).findByText('0 missing, 0 reversed, 0 extra')).toBeTruthy();
  });
});

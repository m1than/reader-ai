// @trace FR-DIAGRAM-12
// The graph control: a keyboard pair is an arrow in the scene (bound, one end arrowhead, a fresh id) and removing a
// pair removes every arrow giving it, one drawn on the canvas included; the form's list equals fromScene; canvas and
// form give the same pairs; "Submit anyway" while marks remain; the key and the edges of the text equivalent hidden
// before the outcome; a pending submit disables the button, a rejected one says so and keeps the scene.
import './testing';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { type GraphItem, GraphAnswer } from './GraphAnswer';
import type { Outcome } from './diff';
import { type SceneElement, fromScene } from './scene';
import type { Pair } from './spec';
import { type Fake, fakes } from './testing-canvas';
import { spec } from './testing';

vi.mock('./Canvas', () => import('./testing-canvas'));

const s = spec('graph-en');
const item: GraphItem = { cell_id: 'k', item_id: 'g1', answer: { type: 'graph', diagram: s.id, rel: 'causes' } };
const N = (id: string) => `${s.id}/${id}`;
const mount = async (submit: (p: Pair[]) => Promise<Outcome>) => {
  const view = render(<GraphAnswer item={item} spec={s} lang="en" submit={submit} />);
  await waitFor(() => expect(fakes.find((f) => f.props.spec === s && f.props.role === 'draw')).toBeDefined(), { timeout: 10_000 });
  return { view, fake: fakes.find((f) => f.props.spec === s && f.props.role === 'draw') as Fake };
};
const add = (root: HTMLElement, from: string, to: string) => {
  const [a, b] = within(root).getAllByRole('combobox');
  fireEvent.change(a!, { target: { value: from } });
  fireEvent.change(b!, { target: { value: to } });
  fireEvent.click(within(root).getByRole('button', { name: 'Add arrow' }));
};
const drawn = (id: string, from: string, to: string): SceneElement => ({
  id, type: 'arrow', startBinding: { elementId: N(from) }, endBinding: { elementId: N(to) }, startArrowhead: null, endArrowhead: 'arrow',
});

describe('GraphAnswer (FR-DIAGRAM-12)', () => {
  it('adds a keyboard pair as a bound arrow with a fresh id and removes every arrow giving a pair', async () => {
    const { view, fake } = await mount(async () => 'correct');
    add(view.container, 'sun', 'heat');
    const arrows = fake.elements.filter((e) => e.type === 'arrow' && e.isDeleted !== true);
    expect(arrows).toHaveLength(1);
    const a = arrows[0]!;
    expect(a.id.startsWith(`${s.id}/`)).toBe(false);
    expect([a.startBinding?.elementId, a.endBinding?.elementId, a.startArrowhead, a.endArrowhead]).toEqual([N('sun'), N('heat'), null, 'arrow']);
    act(() => fake.draw([...fake.elements, drawn('pen-1', 'sun', 'heat')]));
    expect(within(view.container).getAllByRole('listitem')).toHaveLength(1);
    fireEvent.click(within(view.container).getByRole('button', { name: /Remove Sunlight → Heat/ }));
    expect(fake.elements.filter((e) => e.type === 'arrow' && e.isDeleted !== true)).toHaveLength(0);
  });

  it('lists fromScene of the scene, and canvas and form give the same submitted pairs', async () => {
    const submit = vi.fn(async (_pairs: Pair[]) => 'incorrect' as Outcome);
    const { view, fake } = await mount(submit);
    act(() => fake.draw([...fake.elements, drawn('pen-1', 'heat', 'vapour')]));
    add(view.container, 'sun', 'heat');
    const items = within(view.container).getAllByRole('listitem').map((li) => li.textContent);
    expect(items).toHaveLength(fromScene(fake.elements, s).pairs.length);
    fireEvent.click(within(view.container).getByRole('button', { name: 'Submit' }));
    await waitFor(() => expect(submit).toHaveBeenCalledTimes(1));
    expect(submit.mock.calls[0]?.[0]).toEqual(fromScene(fake.elements, s).pairs);
    expect(submit.mock.calls[0]?.[0]).toEqual([['heat', 'vapour'], ['sun', 'heat']]);
  });

  it('asks "Submit anyway" while unbound arrows or free text remain', async () => {
    const submit = vi.fn(async () => 'skipped' as Outcome);
    const { view, fake } = await mount(submit);
    act(() => fake.draw([...fake.elements, { id: 'loose', type: 'arrow', startBinding: null, endBinding: null, endArrowhead: 'arrow' }, { id: 'note', type: 'text', text: 'x', fontFamily: 5, containerId: null }]));
    expect(within(view.container).getByText('1 arrow is not connected')).toBeTruthy();
    expect(within(view.container).getByText('1 text is not inside a box')).toBeTruthy();
    fireEvent.click(within(view.container).getByRole('button', { name: 'Submit' }));
    expect(submit).not.toHaveBeenCalled();
    fireEvent.click(await within(view.container).findByRole('button', { name: 'Submit anyway' }));
    await waitFor(() => expect(submit).toHaveBeenCalledTimes(1));
  });

  it('hides the key before the outcome and shows the reference and the counts after', async () => {
    let resolve: (o: Outcome) => void = () => undefined;
    const { view } = await mount(() => new Promise<Outcome>((r) => { resolve = r; }));
    const text = () => view.container.querySelector('.diagram-text pre')?.textContent ?? '';
    expect(text()).not.toContain('→');
    add(view.container, 'sun', 'heat');
    fireEvent.click(within(view.container).getByRole('button', { name: 'Submit' }));
    await waitFor(() => expect(within(view.container).getByRole('button', { name: 'Submit' }).hasAttribute('disabled')).toBe(true));
    act(() => resolve('incorrect'));
    expect(await within(view.container).findByText('Not quite. Compare with the reference.')).toBeTruthy();
    expect(within(view.container).getByText('2 missing, 0 reversed, 0 extra')).toBeTruthy();
    expect(text()).toContain('Sunlight → causes → Heat');
  });

  it('keeps the scene and offers submitting again when the host rejects', async () => {
    const submit = vi.fn<(p: Pair[]) => Promise<Outcome>>().mockRejectedValueOnce(new Error('network')).mockResolvedValue('correct');
    const { view, fake } = await mount(submit);
    add(view.container, 'sun', 'heat');
    fireEvent.click(within(view.container).getByRole('button', { name: 'Submit' }));
    expect(await within(view.container).findByText('The answer could not be sent.')).toBeTruthy();
    expect(fake.elements.filter((e) => e.type === 'arrow' && e.isDeleted !== true)).toHaveLength(1);
    fireEvent.click(within(view.container).getByRole('button', { name: 'Submit' }));
    expect(await screen.findByText('Correct.')).toBeTruthy();
  });

  it('refuses a spec that is not the item diagram', async () => {
    render(<GraphAnswer item={{ ...item, answer: { ...item.answer, diagram: 'dia:other' } }} spec={s} lang="en" submit={async () => 'correct'} />);
    expect(screen.getByText('This diagram cannot be shown.')).toBeTruthy();
  });
});

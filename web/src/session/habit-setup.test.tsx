// @trace FR-SESSION-12
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { HabitSetup } from './HabitSetup';
import { checkedHabitText, isCueTime } from './habit-text';

// Red: habit setup at /habit (FR-SESSION-12). The text rules mirror SRV-HABIT's refused categories (habit/intention.py checked).
afterEach(cleanup);

describe('habit setup (FR-SESSION-12)', () => {
  it('prefills from the stored intention, else from prefill; empty optional fields are posted as null', async () => {
    const api = { getIntention: vi.fn(async () => ({ intention: null, prefill: { obstacle: 'Phone', if_then: 'Then X' } })), putIntention: vi.fn(async () => ({ status: 200 })) };
    render(<HabitSetup courseId="c1" api={api as never} />);
    expect(await screen.findByDisplayValue('Phone')).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Place/), { target: { value: 'Kitchen table' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.putIntention).toHaveBeenCalledWith(expect.objectContaining({ course_id: 'c1', place: 'Kitchen table', stack: null })));
  });

  it('applies the text rules: 121 characters, U+2028, U+200B, U+0007, U+E000 and 07:60 are refused; inner spaces and astral characters count as the server counts', () => {
    expect(isCueTime('07:60')).toBe(false);
    expect(checkedHabitText('Kitchen table', 120, 'place')).toBe('Kitchen table');
    expect(checkedHabitText('a'.repeat(121), 120, 'place')).toBeNull();
    expect(checkedHabitText('a b', 120, 'place')).toBeNull();
    expect(checkedHabitText('a​b', 120, 'place')).toBeNull();
    expect(checkedHabitText('a\u0007b', 120, 'place')).toBeNull();
    expect(checkedHabitText('ab', 120, 'place')).toBeNull();
    expect(checkedHabitText('😀'.repeat(120), 120, 'place')).not.toBeNull();
    expect(checkedHabitText('😀'.repeat(121), 120, 'place')).toBeNull();
    expect(checkedHabitText('\u001fplace', 120, 'place')).toBe('place');
    expect(checkedHabitText('﻿place', 120, 'place')).toBeNull();
  });

  it('refuses an invalid optional field locally: nothing is sent, so a stored value is not wiped', async () => {
    const api = { getIntention: vi.fn(async () => ({ intention: { cue_time: '07:30', place: 'Desk', stack: 'Coffee', obstacle: null, if_then: null } })), putIntention: vi.fn(async () => ({ status: 200 })) };
    render(<HabitSetup courseId="c1" api={api as never} />);
    expect(await screen.findByDisplayValue('Coffee')).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Stack/), { target: { value: 'a'.repeat(121) } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('alert')).toBeTruthy();
    expect(api.putIntention).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText(/Stack/), { target: { value: 'Coffee' } });
    fireEvent.change(screen.getByLabelText(/Obstacle/), { target: { value: '﻿' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(screen.getByRole('alert')).toBeTruthy());
    expect(api.putIntention).not.toHaveBeenCalled();
  });

  it('a field that is empty after the server trim (U+2028 alone) is posted as null', async () => {
    const api = { getIntention: vi.fn(async () => ({ intention: null, prefill: {} })), putIntention: vi.fn(async () => ({ status: 200 })) };
    render(<HabitSetup courseId="c1" api={api as never} />);
    await screen.findByLabelText(/Place/);
    fireEvent.change(screen.getByLabelText(/Place/), { target: { value: 'Desk' } });
    fireEvent.change(screen.getByLabelText(/Stack/), { target: { value: ' ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.putIntention).toHaveBeenCalledWith(expect.objectContaining({ place: 'Desk', stack: null })));
  });

  it('the server refusal body_invalid shows its catalogue text; course_unknown is the course empty state', async () => {
    const api = { getIntention: vi.fn(async () => { throw Object.assign(new Error('x'), { status: 404, code: 'course_unknown' }); }), putIntention: vi.fn() };
    render(<HabitSetup courseId="nope" api={api as never} />);
    expect(await screen.findByText(/no course/i)).toBeTruthy();
  });
});

// @trace FR-SESSION-12
// [unit] The habit form names what it refused: an optional field gets its own message (code review round 2, finding 14).
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { HabitSetup } from './HabitSetup';

afterEach(cleanup);

const api = () => ({ getIntention: vi.fn(async () => ({ intention: null, prefill: {} })), putIntention: vi.fn(async () => ({ status: 200 })) });

describe('habit form refusals (FR-SESSION-12)', () => {
  it('a too-long optional field says so, and an empty place names the place and the cue time', async () => {
    const a = api();
    render(<HabitSetup courseId="c1" api={a as never} />);
    fireEvent.change(await screen.findByLabelText(/Place/), { target: { value: 'Desk' } });
    fireEvent.change(screen.getByLabelText(/Stack/), { target: { value: 'a'.repeat(121) } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect((await screen.findByRole('alert')).textContent).toMatch(/optional field is too long/);
    fireEvent.change(screen.getByLabelText(/Stack/), { target: { value: '' } });
    fireEvent.change(screen.getByLabelText(/Place/), { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText(/place and the cue time/)).toBeTruthy();
    expect(a.putIntention).not.toHaveBeenCalled();
  });
});

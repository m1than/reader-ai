// @trace FR-SESSION-13
import { cleanup, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { Tracker, metricText, matureCount } from './Progress';

// Red: the progress page (FR-SESSION-13): the tracker, the metrics, the long run and the statements.
afterEach(cleanup);

describe('progress page (FR-SESSION-13)', () => {
  it('the tracker marks each day in text as well as colour', () => {
    render(<Tracker days={[{ day: '2026-12-07', studied: true }, { day: '2026-12-08', studied: false }]} />);
    const grid = screen.getByRole('table');
    expect(within(grid).getByText('studied')).toBeTruthy();
    expect(within(grid).getByText('missed')).toBeTruthy();
  });

  it('null metrics read "not yet"', () => {
    expect(metricText(null)).toBe('not yet');
    expect(metricText(0.5)).toBe('50%');
  });

  it('mature counts cards whose due is at least mature_days after day; at least when the list is capped', () => {
    const cards = [{ due: '2026-12-08' }, { due: '2026-12-31' }, { due: '2027-01-15' }];
    // Green note 2026-12-08 (WEB-SESSION FR-SESSION-13): 12-31 (23 days) and 01-15 (38 days) are mature: 2.
    expect(matureCount({ day: '2026-12-08', cards, rated_count: 3, mature_days: 21 })).toEqual({ count: 2, atLeast: false });
    expect(matureCount({ day: '2026-12-08', cards, rated_count: 5, mature_days: 21 })).toEqual({ count: 2, atLeast: true });
  });
});

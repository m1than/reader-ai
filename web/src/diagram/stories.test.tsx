// @trace FR-DIAGRAM-17
// The stories render through composeStories in jsdom without an error (the canvas stood in by the test canvas): each
// role in English and Russian, a graph item before and after its outcome, the load-failure fallback and refusals.
import './testing';
import { composeStories } from '@storybook/react-vite';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import * as stories from './DiagramView.stories';

vi.mock('./Canvas', () => import('./testing-canvas'));

const composed = composeStories(stories);

describe('stories (FR-DIAGRAM-17)', () => {
  it('declares every required story', () => {
    expect(Object.keys(composed).sort()).toEqual(
      ['CompletionRussian', 'Draw', 'GraphAfter', 'GraphBefore', 'LoadFailed', 'NoneRussian', 'RefusedScene', 'RefusedSpec', 'Worked', 'WorkedDark'].sort(),
    );
  });

  it.each(Object.entries(composed))('%s renders', async (name, Story) => {
    const { container } = render(<Story />);
    if ('play' in Story && typeof Story.play === 'function') await Story.play({ canvasElement: container } as never);
    expect(container.textContent?.length ?? 0).toBeGreaterThan(0);
    if (name === 'GraphAfter') expect(await screen.findByText('No arrows were submitted.')).toBeTruthy();
    if (name === 'LoadFailed') expect(screen.getByText('The diagram could not be loaded.')).toBeTruthy();
  });
});

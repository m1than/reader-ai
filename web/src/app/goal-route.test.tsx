// @trace FR-UI-35
// Goal entry points (WEB-UI FR-UI-35): the lazy /courses/$courseId/goal route renders SRV-GOAL's page inside the one
// main; a bad id renders not-found with no /api/goal request; the route loads the `goal` catalogues with its chunk.
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { load } from './testing/load';
import { goalServer } from '../goal/testkit';

afterEach(cleanup);

const mount = async (path: string) => {
  const { AppRoot } = await load(() => import('./AppRoot'));
  expect(AppRoot).toBeTypeOf('function');
  const server = goalServer();
  await act(async () => {
    render(<AppRoot initialPath={path} fetch={server.fetch} navigateAway={vi.fn()} />);
  });
  return server;
};

describe('goal entry points (FR-UI-35)', () => {
  it('renders the goal page for a valid course id inside the one main', async () => {
    const server = await mount('/courses/5a1c0d2e-0000-4000-8000-000000000c01/goal');
    expect(await screen.findByRole('heading', { level: 1, name: 'Your goal' })).toBeTruthy();
    expect(document.querySelectorAll('main#content')).toHaveLength(1);
    expect(server.to('/api/goal?course_id=5a1c0d2e-0000-4000-8000-000000000c01&language=en')).toHaveLength(1);
  });

  it('renders not-found for a bad id without any /api/goal request', async () => {
    const server = await mount('/courses/a%20b/goal');
    await waitFor(() => expect(screen.getByText(/not found/i)).toBeTruthy());
    expect(server.to('/api/goal')).toEqual([]);
  });

  it('loads the goal catalogues with the lazy chunk; /import loads them too', () => {
    const routes = readFileSync(join(process.cwd(), 'src/app/routes.tsx'), 'utf8');
    expect(routes).toMatch(/lazy\(\s*withAreas\(\(\) => import\('\.\.\/goal\/GoalPage'\)[\s\S]*?\['goal'\]\)/);
    expect(routes).toMatch(/import\('\.\.\/import\/ImportPage'\)[^\n]*\['import', 'import\/plan', 'manage', 'goal'\]/);
    expect(routes).toMatch(/path: '\/courses\/\$courseId\/goal'/);
    const loaders = readFileSync(join(process.cwd(), 'src/ui/ru-loaders.ts'), 'utf8');
    expect(loaders).toMatch(/goal: \(\) => import\('\.\.\/goal\/messages\.ru'\)/);
  });
});

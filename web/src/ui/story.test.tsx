// @trace FR-UI-8
// [unit] A story's stub fetch is the session module's transport only while the story is mounted: the transport is a
// module global, and a later test must not read the last story's stub (WEB-SESSION code review round 3, finding 12).
import { cleanup, render, waitFor } from '@testing-library/react';
import { useEffect } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { getLessons } from '../session/api';
import { withServices } from './story';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('the story decorator sets and resets the session transport (FR-UI-8)', () => {
  it('reads through the story stub while mounted, and through the global fetch after unmount', async () => {
    const stub = vi.fn(async () => new Response('{"lessons":[]}', { status: 200 }));
    const global = vi.fn(async () => new Response('{"lessons":[]}', { status: 200 }));
    vi.stubGlobal('fetch', global);
    const Story = () => {
      useEffect(() => void getLessons(), []);
      return null;
    };
    const Decorated = () => withServices({}, stub as unknown as typeof fetch)(Story as never, {} as never);
    const view = render(<Decorated />);
    await waitFor(() => expect(stub).toHaveBeenCalledTimes(1));
    expect(global).not.toHaveBeenCalled();
    view.unmount();
    await getLessons();
    expect(global).toHaveBeenCalledTimes(1);
    expect(stub).toHaveBeenCalledTimes(1);
  });
});

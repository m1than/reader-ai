// @trace FR-KBUI-10
// WEB-KB's "Download my knowledge" (FR-KBUI-10): a plain link with a valueless download attribute and no request of its
// own. The browser downloads the archive; the page never fetches it, and the 200, 500 and 401 cases are the browser
// matrix's (FR-KBUI-13, e2e/web/kb/knowledge.spec.ts).
import { cleanup, fireEvent, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { mount, pageOf } from './knowledge-testkit';

afterEach(cleanup);

const download = () => pageOf(() => import('./DownloadKnowledge'), 'DownloadKnowledge');

describe('Download my knowledge (FR-KBUI-10)', () => {
  it('renders the link with its href and a valueless download attribute, and the note', async () => {
    await mount(await download(), {}, {});
    const link = await screen.findByRole('link', { name: 'Download my knowledge' });
    expect(link.getAttribute('href')).toBe('/api/export');
    expect(link.hasAttribute('download')).toBe(true);
    expect(link.getAttribute('download')).toBe('');
    expect(
      screen.getByText(
        'Your archive holds your courses, notebooks, notes, bookmarks, tutor questions, uploaded books, learner events, diagnoses and goals, with a manifest of checksums.',
      ),
    ).toBeTruthy();
  });

  it('sends no request on render or on click, and keeps no state', async () => {
    const page = await mount(await download(), {}, {});
    const link = await screen.findByRole('link', { name: 'Download my knowledge' });
    fireEvent.click(link);
    expect(page.calls).toEqual([]);
    expect(page.fetch).not.toHaveBeenCalled();
  });
});

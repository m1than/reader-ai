// @trace FR-AUTHORING-6 VEC-AUTHORING-2
// Refused and failed proposals (WEB-AUTHORING FR-AUTHORING-6): every refusal code of VEC-AUTHORING-2 has its text, an
// unknown code gets the fallback without its code, and a failed proposal shows its text and no decision control.
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { readYaml } from '../../app/testing/fixtures';
import { fakePort, member, proposal } from '../testkit';
import { SectorsReview } from './SectorsReview';

afterEach(cleanup);

type Code = { code: string; kind: string; text_en: string; text_en_g1?: string };
const CODES = readYaml<{ codes: Code[] }>('spec/fixtures/WEB-AUTHORING/codes.yaml').codes;
const MEMBERS = [member('L01', 'w01', 'Intro to loops')];

const showing = (p: ReturnType<typeof proposal>) =>
  render(<SectorsReview courseId="c-fixture" port={fakePort({ sectors: async () => ({ approved: null, proposals: [p], lessons: MEMBERS }) })} />);

describe('refused proposals (FR-AUTHORING-6)', () => {
  it.each(CODES.filter((c) => c.kind === 'refusal').map((c) => [c.code, c.text_en_g1 ?? c.text_en] as const))(
    'the refusal code %s shows its text',
    async (code, text) => {
      showing(proposal({ state: 'refused', refused: code, sectors: [] }));
      expect(await screen.findByText(text, { exact: false })).toBeTruthy();
    },
  );

  it('an unmapped code shows "The proposal was refused." and not the code', async () => {
    showing(proposal({ state: 'refused', refused: 'mystery_code', sectors: [] }));
    expect(await screen.findByText('The proposal was refused.')).toBeTruthy();
    expect(screen.queryByText(/mystery_code/)).toBeNull();
  });

  it('a failed proposal shows "The proposal stopped before it finished." and Propose sectors, with no decision control', async () => {
    showing(proposal({ state: 'failed', sectors: [] }));
    expect(await screen.findByText('The proposal stopped before it finished.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Propose sectors' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Reject' })).toBeNull();
  });
});

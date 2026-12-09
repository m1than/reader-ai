// The G1 screen's content (WEB-AUTHORING FR-AUTHORING-2..6): the approved taxonomy, the newest proposal, Approve and
// Reject with their stale and in-flight rules, Propose sectors behind a confirm when a proposal would be replaced, and
// the errors of each route. Server state is the truth; a live wake-up only re-reads (FR-AUTHORING-10).
import { Button } from '@acme/ui/button';
import { Dialog } from '@acme/ui/dialog';
import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { useT, textLang } from '../../ui/i18n';
import { codeOf, dateText, isNotFound, isStale, useReturnFocus, usd } from '../common';
import type { AuthoringPort, Member, Proposal, ProposalState, Sectors, SectorView } from '../api';
import { useLiveWake } from '../live';
import { usePoll } from '../poll';
import en from '../messages.en';

type Read = { kind: 'loading' } | { kind: 'error' } | { kind: 'archived' } | { kind: 'notfound' } | { kind: 'ready'; data: Sectors; outdated: boolean };

const STATE_KEY = {
  drafting: 'state.drafting',
  proposed: 'state.proposed',
  approved: 'state.approved',
  rejected: 'state.rejected',
  withdrawn: 'state.withdrawn',
  refused: 'state.refused',
  failed: 'state.failed',
} as const satisfies Record<ProposalState, keyof typeof en>;

/** The sector's lessons: the membership's titles in membership order. An id with no membership entry is named "A lesson
 * no longer in this course" (no id, no title) in its place: right after the nearest id before it in the sector's own list
 * that is already shown, or first. */
const sectorLessons = (sector: SectorView, members: readonly Member[]): { key: string; member: Member | null }[] => {
  const byId = new Map(members.map((m) => [m.plan_lesson_id, m]));
  const wanted = new Set(sector.lessons);
  const out: { key: string; member: Member | null }[] = members
    .filter((m) => wanted.has(m.plan_lesson_id))
    .map((m) => ({ key: m.plan_lesson_id, member: m }));
  sector.lessons.forEach((id, i) => {
    if (byId.has(id)) return;
    const before = sector.lessons.slice(0, i).reverse().find((x) => out.some((row) => row.key === x));
    const at = before === undefined ? 0 : out.findIndex((row) => row.key === before) + 1;
    out.splice(at, 0, { key: id, member: null });
  });
  return out;
};

export interface SectorsReviewProps {
  courseId: string;
  port: AuthoringPort;
  /** The shell's not-found view, rendered for every 404 (FR-AUTHORING-4). */
  notFound?: ReactNode;
}

export function SectorsReview({ courseId, port, notFound = null }: SectorsReviewProps) {
  const t = useT('authoring', en);
  const [read, setRead] = useState<Read>({ kind: 'loading' });
  const [busy, setBusy] = useState<string | null>(null); // 'propose' or the proposal id whose decision is in flight
  const [notice, setNotice] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const inFlight = useRef(false);
  const proposeControl = useRef<HTMLButtonElement>(null);
  const reasonId = useId();
  useReturnFocus(confirm, proposeControl);

  const load = useCallback(async () => {
    try {
      const data = await port.sectors(courseId);
      setRead({ kind: 'ready', data, outdated: false });
    } catch (e) {
      if (codeOf(e) === 'lesson_inactive') setRead({ kind: 'archived' });
      else if (isNotFound(e)) setRead({ kind: 'notfound' });
      else setRead((prev) => (prev.kind === 'ready' ? { ...prev, outdated: true } : { kind: 'error' }));
    }
  }, [port, courseId]);

  useEffect(() => {
    void load();
  }, [load]);
  useLiveWake(() => void load());

  // FR-AUTHORING-5, -9: a drafting proposal is read again every COMPILE_POLL_MS for at most COMPILE_POLL_MAX_MS, then Refresh.
  const drafting = read.kind === 'ready' && read.data.proposals[0]?.state === 'drafting';
  const draft = usePoll(drafting, read, load);

  if (read.kind === 'notfound') return <>{notFound}</>;
  if (read.kind === 'loading') return <p role="status">{t('g1.loading')}</p>;
  if (read.kind === 'error')
    return (
      <div role="alert">
        <h2>{t('g1.error.title')}</h2>
        <p>{t('g1.error.body')}</p>
        <Button variant="outline" color="neutral" onClick={() => void load()}>
          {t('progress.try_again')}
        </Button>
      </div>
    );
  if (read.kind === 'archived') return <p>{t('g1.archived')}</p>;

  const { data, outdated } = read;
  const newest = data.proposals[0] ?? null;
  const stale = newest !== null && isStale(newest, data.lessons);
  const locale = t.locale;

  const decide = async (p: Proposal, approve: boolean) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(p.id);
    setNotice(null);
    try {
      await port.decide(p.id, approve);
      await load();
    } catch (e) {
      const code = codeOf(e);
      if (code === 'lesson_inactive') setRead({ kind: 'archived' });
      else if (isNotFound(e)) setRead({ kind: 'notfound' });
      else if (code === 'proposal_stale') {
        setNotice(t('g1.stale'));
        await load();
      } else if (code === 'proposal_decided') {
        setNotice(t('g1.decided'));
        await load();
      } else if (code === 'proposal_not_ready') await load();
      else {
        setNotice(t('g1.decide.network'));
        await load(); // a network error or a 5xx: re-read first; the decision is offered again only if the read allows it
      }
    } finally {
      inFlight.current = false;
      setBusy(null);
    }
  };

  const propose = async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy('propose');
    setNotice(null);
    try {
      const p = await port.propose(courseId);
      setRead((prev) =>
        prev.kind === 'ready' ? { ...prev, data: { ...prev.data, proposals: [p, ...prev.data.proposals.filter((x) => x.id !== p.id)] } } : prev,
      );
    } catch (e) {
      const code = codeOf(e);
      if (code === 'lesson_inactive') setRead({ kind: 'archived' });
      else if (isNotFound(e)) setRead({ kind: 'notfound' });
      else if (code === 'no_plan') setNotice(t('g1.no_plan'));
      else setNotice(t('g1.decide.network'));
    } finally {
      inFlight.current = false;
      setBusy(null);
    }
  };

  const proposeClick = () => {
    if (newest !== null && (newest.state === 'drafting' || newest.state === 'proposed')) setConfirm(true);
    else void propose();
  };

  const decisionReason = stale ? t('g1.stale') : outdated ? t('progress.outdated') : busy !== null ? t('g1.in_flight') : null;
  const decisionOff = busy !== null || outdated || stale;

  return (
    <div className="page">
      <section aria-label={t('g1.approved')}>
        <h2>{t('g1.approved')}</h2>
        {data.approved === null ? (
          <p>{t('g1.approved.none')}</p>
        ) : (
          <>
            <p>{t('g1.approved.version', { version: data.approved.version })}</p>
            <p>{t('g1.approved.at', { date: dateText(data.approved.approved_at, locale) })}</p>
            {data.approved.sectors.map((sector) => (
              <div key={sector.id}>
                <h3 lang={textLang(sector.title)}>{sector.title}</h3>
                <ul>
                  {sectorLessons(sector, data.lessons).map(({ key, member }) => (
                    <li key={key} lang={member ? textLang(member.title) : undefined}>
                      {member ? member.title : t('g1.lesson_missing')}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </>
        )}
      </section>

      <section aria-label={t('g1.proposed')}>
        <h2>{t('g1.proposed')}</h2>
        {newest === null ? (
          <p>{t('g1.proposal.none')}</p>
        ) : (
          <>
            <p>
              <span>{t('g1.state')}: </span>
              {t(STATE_KEY[newest.state])}
            </p>
            <p>{t('g1.proposal.cost', { cost: usd(newest.cost_usd, locale) })}</p>
            {newest.state === 'drafting' && <p role="status">{t('g1.drafting')}</p>}
            {newest.state === 'drafting' && draft.expired && (
              <Button variant="outline" color="neutral" onClick={draft.restart}>
                {t('progress.refresh')}
              </Button>
            )}
            {newest.state === 'refused' && <p>{t.maybe(`code.${newest.refused ?? ''}`, undefined, t('g1.refused.unknown'))}</p>}
            {newest.state === 'failed' && <p>{t('g1.failed')}</p>}
            {newest.sectors.map((sector) => (
              <div key={sector.id}>
                <h3 lang={textLang(sector.title)}>{sector.title}</h3>
                <ul>
                  {sectorLessons(sector, data.lessons).map(({ key, member }) => (
                    <li key={key} lang={member ? textLang(member.title) : undefined}>
                      {member ? member.title : t('g1.lesson_missing')}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
            {newest.state === 'proposed' && (
              <div>
                <Button
                  disabled={decisionOff}
                  aria-describedby={decisionReason ? reasonId : undefined}
                  onClick={() => void decide(newest, true)}
                >
                  {t('g1.approve')}
                </Button>{' '}
                <Button
                  variant="outline"
                  color="neutral"
                  disabled={decisionOff}
                  aria-describedby={decisionReason ? reasonId : undefined}
                  onClick={() => void decide(newest, false)}
                >
                  {t('g1.reject')}
                </Button>
                {decisionReason && (
                  <p id={reasonId} className="muted">
                    {decisionReason}
                  </p>
                )}
              </div>
            )}
          </>
        )}
        {notice && <p role="status">{notice}</p>}
        <Button
          ref={proposeControl}
          variant="outline"
          color="neutral"
          disabled={busy !== null}
          onClick={proposeClick}
        >
          {t('g1.propose')}
        </Button>
      </section>

      <Dialog.Root open={confirm} onOpenChange={setConfirm}>
        <Dialog.Portal>
          <Dialog.Backdrop />
          <Dialog.Popup>
            <Dialog.Title>{t('g1.propose.title')}</Dialog.Title>
            <Dialog.Description>{t('g1.propose.again', { cost: usd(newest?.cost_usd ?? '0', locale) })}</Dialog.Description>
            <div className="dialog-actions">
              <Dialog.Close>{t('cancel')}</Dialog.Close>
              <Button
                onClick={() => {
                  setConfirm(false);
                  void propose();
                }}
              >
                {t('g1.propose')}
              </Button>
            </div>
          </Dialog.Popup>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}

export type { Sectors };

// The G2 screen's content (WEB-AUTHORING FR-AUTHORING-7, -8): the run's G2 block by its g2_state, Publish this revision
// behind a confirm, and the stale rule. Server state is the truth: "Published" comes only from a read or the 200 answer.
import { Button } from '@acme/ui/button';
import { Dialog } from '@acme/ui/dialog';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { useT } from '../../ui/i18n';
import { codeOf, g2Of, isNotFound, useReturnFocus } from '../common';
import type { AuthoringPort, RunBody } from '../api';
import { CompileProgress } from '../progress/CompileProgress';
import en from '../messages.en';

/** The states whose run is finished: the G2 block applies (FR-AUTHORING-7's precedence). */
const FINISHED = new Set(['converged', 'open_findings', 'budget_exhausted']);

export interface LessonReviewProps {
  runId: string;
  port: AuthoringPort;
  notFound?: ReactNode;
}

export function LessonReview({ runId, port, notFound }: LessonReviewProps) {
  return (
    <CompileProgress runId={runId} port={port} notFound={notFound}>
      {(run, reload, outdated) => <G2Block run={run} port={port} reload={reload} outdated={outdated} notFound={notFound} />}
    </CompileProgress>
  );
}

interface G2Props {
  run: RunBody;
  port: AuthoringPort;
  reload: () => Promise<void>;
  outdated: boolean;
  notFound?: ReactNode;
}

function G2Block({ run, port, reload, outdated, notFound = null }: G2Props) {
  const t = useT('authoring', en);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [published, setPublished] = useState<string | null>(null);
  const [inactive, setInactive] = useState(false);
  const [missing, setMissing] = useState(false);
  const [newer, setNewer] = useState<string | 'same' | 'error' | null>(null);
  const [staleRetry, setStaleRetry] = useState(0);
  const control = useRef<HTMLButtonElement>(null);
  const inFlight = useRef(false);
  const reasonId = useId();
  useReturnFocus(open, control);

  const g2 = g2Of(run.g2_state);

  // FR-AUTHORING-8, the stale rule: the lesson's newest run decides; the screen never compares shas itself.
  useEffect(() => {
    if (g2 !== 'stale') return;
    let alive = true;
    void port
      .latestCompile(run.lesson_id)
      .then((latest) => {
        if (alive) setNewer(latest !== null && latest.run_id !== run.run_id ? latest.run_id : 'same');
      })
      .catch(() => {
        if (alive) setNewer('error');
      });
    return () => {
      alive = false;
    };
  }, [g2, port, run.lesson_id, run.run_id, staleRetry]);

  if (missing) return <>{notFound}</>;
  if (!FINISHED.has(run.state)) return null;

  const publish = async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    try {
      const answer = await port.publish(run.run_id);
      setPublished(answer.published_sha256);
      setOpen(false);
      await reload();
    } catch (e) {
      setOpen(false);
      if (isNotFound(e)) setMissing(true);
      else if (codeOf(e) === 'lesson_inactive') setInactive(true);
      else await reload(); // 409 states and network errors: the read decides what is offered again (INV-AUTHORING-4)
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };

  const lessonLink = (text: string) => (
    <a href={`/lessons/${encodeURIComponent(run.lesson_id)}`}>{text}</a>
  );

  if (g2 === 'waiting') {
    const blocked = inactive || outdated;
    const reason = inactive ? t('g2.inactive') : outdated ? t('g2.reason.outdated') : busy ? t('g2.in_flight') : null;
    return (
      <section aria-label={t('g2.publish')}>
        {published !== null ? (
          <p>{t('g2.published.sha', { sha: published.slice(0, 12) })}</p>
        ) : (
          <>
            <Button
              ref={control}
              disabled={busy || blocked}
              aria-describedby={reason ? reasonId : undefined}
              onClick={() => setOpen(true)}
            >
              {t('g2.publish')}
            </Button>
            {reason && <p id={reasonId} className="muted">{reason}</p>}
          </>
        )}
        <Dialog.Root open={open} onOpenChange={setOpen}>
          <Dialog.Portal>
            <Dialog.Backdrop />
            <Dialog.Popup>
              <Dialog.Title>{t('g2.publish.title')}</Dialog.Title>
              <Dialog.Description>{t('g2.publish.body', { lesson: run.lesson_id })}</Dialog.Description>
              <div className="dialog-actions">
                <Dialog.Close>{t('cancel')}</Dialog.Close>
                <Button disabled={busy} onClick={() => void publish()}>
                  {t('g2.publish')}
                </Button>
              </div>
            </Dialog.Popup>
          </Dialog.Portal>
        </Dialog.Root>
      </section>
    );
  }

  if (g2 === 'not_publishable') {
    const failing = run.g2?.failing ?? [];
    const blocking = run.g2?.blocking_open ?? 0;
    return (
      <section aria-label={t('g2.reason.not_publishable')}>
        <ul>
          {failing.map((code) => (
            <li key={code}>{t.maybe(`code.${code}`, undefined, t('g2.failing.unknown'))}</li>
          ))}
        </ul>
        {blocking > 0 && <p>{t('g2.blocking', { count: blocking })}</p>}
        <p>{lessonLink(t('g2.open_lesson'))}</p>
        <Button disabled aria-describedby={reasonId}>
          {t('g2.publish')}
        </Button>
        <p id={reasonId} className="muted">
          {t('g2.reason.not_publishable')}
        </p>
      </section>
    );
  }

  if (g2 === 'stale') {
    if (newer === null) return null;
    if (newer === 'error')
      return (
        <div role="alert">
          <p>{t('progress.error')}</p>
          <Button variant="outline" color="neutral" onClick={() => setStaleRetry((n) => n + 1)}>
            {t('progress.try_again')}
          </Button>
        </div>
      );
    if (newer === 'same')
      return (
        <section>
          <p>{t('g2.compile_again')}</p>
          <p>{lessonLink(t('g2.open_lesson_compile'))}</p>
        </section>
      );
    return (
      <section>
        <p>
          <a href={`/compiles/${encodeURIComponent(newer)}/review`}>{t('g2.newer')}</a>
        </p>
      </section>
    );
  }

  if (g2 === 'published')
    return <p>{published !== null ? t('g2.published.sha', { sha: published.slice(0, 12) }) : t('g2.published')}</p>;

  if (run.g2 == null) return <p>{t('g2.no_report')}</p>;
  return null;
}

// The run's own read and its progress (WEB-AUTHORING FR-AUTHORING-9): one read of GET /api/compiles/{run_id}, repeated
// every COMPILE_POLL_MS only while the run is running or stalled and the tab is visible, for at most COMPILE_POLL_MAX_MS
// from the last start or Refresh (usePoll). The status line is FR-UI-15's copy (describeRun) and names the stage only. A
// failed read keeps the last progress, marked as possibly out of date. A 404 renders the shell's not-found view (FR-AUTHORING-4).
// Live wake-ups re-read it (FR-AUTHORING-10).
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { describeRun } from '../../app/compile/model';
import appEn from '../../app/messages.en';
import { useT } from '../../ui/i18n';
import { codeOf, isNotFound } from '../common';
import type { AuthoringPort, RunBody } from '../api';
import { useLiveWake } from '../live';
import { usePoll } from '../poll';
import en from '../messages.en';

type Read = { kind: 'loading' } | { kind: 'ready'; run: RunBody; outdated: boolean } | { kind: 'error'; code: string } | { kind: 'notfound' };

export interface CompileProgressProps {
  runId: string;
  port: AuthoringPort;
  /** The shell's not-found view, rendered for every 404 (FR-AUTHORING-4). */
  notFound?: ReactNode;
  /** The screen's content for the run; `reload` re-reads it, `outdated` is true after a failed read (INV-AUTHORING-2),
   * and `onNotFound` replaces the whole screen with the not-found view (a 404 on an action). */
  children?: (run: RunBody, reload: () => Promise<void>, outdated: boolean, onNotFound: () => void) => ReactNode;
}

const POLLING = new Set(['running', 'stalled']);

export function CompileProgress({ runId, port, notFound = null, children }: CompileProgressProps) {
  const t = useT('authoring', en);
  const at = useT('app', appEn);
  const [read, setRead] = useState<Read>({ kind: 'loading' });
  // A 404 on an action of the screen (publish): the whole screen becomes the not-found view (FR-AUTHORING-4).
  const [missing, setMissing] = useState(false);
  const onNotFound = useCallback(() => setMissing(true), []);

  const reload = useCallback(async () => {
    try {
      const run = await port.run(runId);
      setRead({ kind: 'ready', run, outdated: false });
    } catch (e) {
      if (isNotFound(e)) setRead({ kind: 'notfound' });
      else setRead((prev) => (prev.kind === 'ready' ? { ...prev, outdated: true } : { kind: 'error', code: codeOf(e) }));
    }
  }, [port, runId]);

  useEffect(() => {
    void reload();
  }, [reload]);
  useLiveWake(() => void reload());

  const polling = read.kind === 'ready' && POLLING.has(read.run.state);
  const { expired, restart } = usePoll(polling, read, reload);

  // The not-found view renders on its own: NotFound is a page of its own (app/NotFound.tsx).
  if (missing || read.kind === 'notfound') return <>{notFound}</>;
  if (read.kind === 'loading')
    return (
      <div className="page">
        <p role="status">{t('g2.loading')}</p>
      </div>
    );
  if (read.kind === 'error')
    return (
      <div className="page">
        <div role="alert">
          <p>{t('progress.error')}</p>
          <button type="button" onClick={() => void reload()}>
            {t('progress.try_again')}
          </button>
        </div>
      </div>
    );

  const { run, outdated } = read;
  const described = describeRun(run, at);
  const cancelled = run.state === 'cancelled';
  const statusText = cancelled ? t('g2.cancelled') : described.text;
  return (
    <div className="page">
      {statusText !== null && <p role="status">{statusText}</p>}
      {described.action !== null && (
        <p>
          <a href={`/lessons/${encodeURIComponent(run.lesson_id)}`}>{t('g2.open_lesson_compile')}</a>
        </p>
      )}
      {outdated && <p className="muted">{t('progress.outdated')}</p>}
      {expired && (
        <button type="button" onClick={restart}>
          {t('progress.refresh')}
        </button>
      )}
      {children?.(run, reload, outdated, onNotFound)}
    </div>
  );
}

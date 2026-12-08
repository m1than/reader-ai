// The run's own read and its progress (WEB-AUTHORING FR-AUTHORING-9): one read of GET /api/compiles/{run_id}, repeated
// every COMPILE_POLL_MS only while the run is running or stalled and the tab is visible, for at most COMPILE_POLL_MAX_MS
// from the last start or Refresh. The status line is FR-UI-15's copy (describeRun) and names the stage only. A failed
// read keeps the last progress, marked as possibly out of date. Live wake-ups re-read it (FR-AUTHORING-10).
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { describeRun, COMPILE_POLL_MAX_MS, COMPILE_POLL_MS } from '../../app/compile/model';
import appEn from '../../app/messages.en';
import { useT } from '../../ui/i18n';
import { codeOf } from '../common';
import type { AuthoringPort, RunBody } from '../api';
import { useLiveWake } from '../live';
import en from '../messages.en';

type Read = { kind: 'loading' } | { kind: 'ready'; run: RunBody; outdated: boolean } | { kind: 'error'; code: string };

export interface CompileProgressProps {
  runId: string;
  port: AuthoringPort;
  /** The screen's content for the run; `reload` re-reads it, `outdated` is true after a failed read (INV-AUTHORING-2). */
  children?: (run: RunBody, reload: () => Promise<void>, outdated: boolean) => ReactNode;
}

const POLLING = new Set(['running', 'stalled']);

export function CompileProgress({ runId, port, children }: CompileProgressProps) {
  const t = useT('authoring', en);
  const at = useT('app', appEn);
  const [read, setRead] = useState<Read>({ kind: 'loading' });
  const [, setTick] = useState(0);
  // The start of the polling window: the query's start, restarted by Refresh.
  const windowStart = useRef(Date.now());

  const reload = useCallback(async () => {
    try {
      const run = await port.run(runId);
      setRead({ kind: 'ready', run, outdated: false });
    } catch (e) {
      setRead((prev) => (prev.kind === 'ready' ? { ...prev, outdated: true } : { kind: 'error', code: codeOf(e) }));
    }
  }, [port, runId]);

  useEffect(() => {
    void reload();
  }, [reload]);
  useLiveWake(() => void reload());

  const polling = read.kind === 'ready' && POLLING.has(read.run.state);
  const expired = polling && Date.now() - windowStart.current >= COMPILE_POLL_MAX_MS;

  useEffect(() => {
    if (!polling || expired || document.visibilityState === 'hidden') return undefined;
    const timer = setTimeout(() => void reload(), COMPILE_POLL_MS);
    return () => clearTimeout(timer);
  }, [polling, expired, read, reload]);

  if (read.kind === 'loading') return <p role="status">{t('g2.loading')}</p>;
  if (read.kind === 'error')
    return (
      <div role="alert">
        <p>{t('progress.error')}</p>
        <button type="button" onClick={() => void reload()}>
          {t('progress.try_again')}
        </button>
      </div>
    );

  const { run, outdated } = read;
  const described = describeRun(run, at);
  const cancelled = run.state === 'cancelled';
  const statusText = cancelled ? t('g2.cancelled') : described.text;
  return (
    <>
      {statusText !== null && <p role="status">{statusText}</p>}
      {described.action !== null && (
        <p>
          <a href={`/lessons/${encodeURIComponent(run.lesson_id)}`}>{t('g2.open_lesson_compile')}</a>
        </p>
      )}
      {outdated && <p className="muted">{t('progress.outdated')}</p>}
      {expired && (
        <button
          type="button"
          onClick={() => {
            windowStart.current = Date.now();
            setTick((n) => n + 1);
            void reload();
          }}
        >
          {t('progress.refresh')}
        </button>
      )}
      {children?.(run, reload, outdated)}
    </>
  );
}

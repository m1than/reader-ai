// The owner's compile control (WEB-UI FR-UI-15; WEB-NOTEBOOK FR-NOTEBOOK-12): the run state, the draft chip, Compile
// or Retry with a confirm, and polling with a 30-minute stop. Keyed on the run's state, never on `latest_sha256` alone:
// the draft step writes a revision long before the run ends.
import { Button } from '@acme/ui/button';
import { Chip } from '@acme/ui/chip';
import { Dialog } from '@acme/ui/dialog';
import { type QueryClient, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { Link } from '@tanstack/react-router';
import { ApiError, type CompileStatus, type LessonSummary } from '../api';
import { useServices } from '../context';
import en from '../messages.en';
import { textLang, useT } from '../../ui/i18n';
import { queries } from '../queries';
import {
  COMPILE_POLL_MAX_MS,
  RUN_CAP_USD,
  describeRun,
  estimateLines,
  isOpen,
  money,
  pollInterval,
  polls,
  postOutcome,
  submitAction,
} from './model';

export const DRAFT_CHIP = en['compile.draft_chip'];

// SRV-PIPELINE FR-PIPELINE-36's g2_state values the link needs; any other value (or none) is read as null.
const REVIEW_STATES = new Set(['waiting', 'not_publishable', 'stale', 'published']);

// The start of each query's polling window, per query client (FR-UI-15's 30-minute stop).
const windows = new WeakMap<QueryClient, Map<string, number>>();
const windowStart = (client: QueryClient, key: string): number => {
  let byKey = windows.get(client);
  if (!byKey) {
    byKey = new Map();
    windows.set(client, byKey);
  }
  let start = byKey.get(key);
  if (start === undefined) {
    start = Date.now();
    byKey.set(key, start);
  }
  return start;
};
const restartWindow = (client: QueryClient, key: string) => {
  windowStart(client, key);
  windows.get(client)?.set(key, Date.now());
};
// The polling runs each query has seen: a run it has not polled before (started anywhere) restarts its window.
const seenRuns = new WeakMap<QueryClient, Map<string, Set<string>>>();
const windowFor = (client: QueryClient, key: string, polling: readonly CompileStatus[]): number => {
  let byKey = seenRuns.get(client);
  if (!byKey) {
    byKey = new Map();
    seenRuns.set(client, byKey);
  }
  let seen = byKey.get(key);
  if (!seen) {
    seen = new Set();
    byKey.set(key, seen);
  }
  const known = seen;
  const fresh = polling.filter((r) => !known.has(r.run_id));
  if (fresh.length > 0) {
    for (const r of fresh) known.add(r.run_id);
    restartWindow(client, key);
  }
  return windowStart(client, key);
};
const pollingRuns = (runs: readonly CompileStatus[]) => runs.filter((r) => polls(r.state));

type Source = 'list' | 'page';

interface RunState {
  /** undefined: not known (loading or failed); null: no run (list: no open run). */
  run: CompileStatus | null | undefined;
  failed: boolean;
  /** Whether the query's data asks for polling (before the window). */
  active: boolean;
  updatedAt: number;
  windowKey: string;
}

function useRunState(lesson: LessonSummary, source: Source): RunState {
  const { api } = useServices();
  const client = useQueryClient();
  const q = queries(api);
  const listKey = 'compiles';
  const pageKey = `compile:${lesson.lesson_id}`;
  const list = useQuery({
    ...q.openCompiles(),
    enabled: source === 'list',
    refetchInterval: (query) => {
      const active = pollingRuns(query.state.data?.runs ?? []);
      return pollInterval(active.length > 0 ? 'running' : null, windowFor(client, listKey, active), Date.now());
    },
  });
  const page = useQuery({
    ...q.compile(lesson.lesson_id),
    enabled: source === 'page',
    refetchInterval: (query) => {
      const run = query.state.data;
      return pollInterval(run?.state ?? null, windowFor(client, pageKey, run ? pollingRuns([run]) : []), Date.now());
    },
  });
  if (source === 'list') {
    const data = list.data;
    const active = pollingRuns(data?.runs ?? []);
    windowFor(client, listKey, active); // also at render: a newly seen run restarts the window
    return {
      run: data ? (data.runs.find((r) => r.lesson_id === lesson.lesson_id) ?? null) : undefined,
      failed: list.isError,
      active: active.length > 0,
      updatedAt: list.dataUpdatedAt,
      windowKey: listKey,
    };
  }
  const run = page.data;
  windowFor(client, pageKey, run ? pollingRuns([run]) : []);
  return {
    run,
    failed: page.isError,
    active: polls(run?.state ?? null),
    updatedAt: page.dataUpdatedAt,
    windowKey: pageKey,
  };
}

function EstimateText({ lessonId, onEmpty }: { lessonId: string; onEmpty: (empty: boolean) => void }) {
  const { api } = useServices();
  const q = useQuery(queries(api).estimate(lessonId));
  const t = useT('app', en);
  const shown = q.data ? estimateLines(q.data, t) : null;
  const empty = shown?.empty ?? false;
  useEffect(() => onEmpty(empty), [empty, onEmpty]);
  const stops = <p>{t('compile.stops_at', { cap: q.data?.run_cap_usd ?? RUN_CAP_USD })}</p>;
  if (q.isPending)
    return (
      <>
        <p className="muted">{t('compile.estimating')}</p>
        {stops}
      </>
    );
  return (
    <>
      {shown ? shown.lines.map((line) => <p key={line}>{line}</p>) : <p>{t('compile.no_estimate')}</p>}
      {stops}
    </>
  );
}

export interface CompileControlProps {
  lesson: LessonSummary;
  /** `list`: the run state from GET /api/compiles; `page`: the lesson's own status read. */
  source: Source;
  /** Stories only: start with the confirm open. */
  defaultOpen?: boolean;
}

export function CompileControl({ lesson, source, defaultOpen = false }: CompileControlProps) {
  const { api, notify } = useServices();
  const client = useQueryClient();
  const state = useRunState(lesson, source);
  const t = useT('app', en);
  const { run } = state;
  const [open, setOpen] = useState(defaultOpen);
  const [mode, setMode] = useState<'compile' | 'resume'>('compile');
  const [alert, setAlert] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [empty, setEmpty] = useState(false);
  const [focusStatus, setFocusStatus] = useState(false);
  const [, setRefreshed] = useState(0);
  const inFlight = useRef(false);
  const statusRef = useRef<HTMLSpanElement>(null);
  const previous = useRef<CompileStatus | null | undefined>(undefined);
  const invalidatedFor = useRef<string | null>(null);

  const published = lesson.latest_sha256 !== null;
  const known = run !== undefined;
  // WEB-AUTHORING revision (FR-UI-15 (2)): a run whose g2_state is one of the four states links to the G2 screen.
  // A run still in progress has no g2_state (runs.py:331-332); the link never shows for one.
  const reviewable =
    run !== null && run !== undefined && REVIEW_STATES.has(run.g2_state ?? '') && !polls(run.state);
  const review =
    reviewable && run ? (
      <Link to="/compiles/$runId/review" params={{ runId: run.run_id }} className="compile-review">
        {t('compile.review')}
      </Link>
    ) : null;
  const described = known ? describeRun(run, t) : null;
  const openRun = run ? isOpen(run.state) : false;
  const expired =
    state.active &&
    Boolean(run && polls(run.state)) &&
    state.updatedAt > 0 &&
    Date.now() - windowStart(client, state.windowKey) >= COMPILE_POLL_MAX_MS;

  const invalidateLesson = () => {
    void client.invalidateQueries({ queryKey: ['lessons'] });
    void client.invalidateQueries({ queryKey: ['lesson', lesson.lesson_id] });
  };
  const refetchRun = async () => {
    restartWindow(client, state.windowKey);
    await Promise.all([
      client.invalidateQueries({ queryKey: ['compiles'] }),
      client.invalidateQueries({ queryKey: ['compile', lesson.lesson_id] }),
    ]);
  };

  // A newer revision than the row's, or a run that stopped polling (or left the open runs): reload the lesson.
  useEffect(() => {
    if (!known) return;
    const before = previous.current;
    previous.current = run;
    const sha = run?.latest_sha256 ?? null;
    if (sha !== null && sha !== lesson.latest_sha256 && invalidatedFor.current !== sha) {
      invalidatedFor.current = sha;
      invalidateLesson();
      return;
    }
    if (before && polls(before.state) && !(run && polls(run.state))) invalidateLesson();
  }, [run, known]);

  const text = described?.text ?? null;
  useEffect(() => {
    if (focusStatus && !open && text && statusRef.current) {
      statusRef.current.focus();
      setFocusStatus(false);
    }
  }, [focusStatus, open, text]);

  // WEB-MANAGE FR-MANAGE-4 (SRV-LESSON FR-LESSON-30): a finished run's status belongs to its final revision; after a
  // revert to another one, the page says so until a run reports on the current revision.
  const runSha = run ? ((run as { final_sha256?: string | null }).final_sha256 ?? run.latest_sha256) : null;
  if (source === 'page' && run && !isOpen(run.state) && !polls(run.state) && published && runSha !== null && runSha !== lesson.latest_sha256)
    return (
      <span className="compile-control">
        <span className="compile-status">{t('compile.reverted')}</span>
        {review}
      </span>
    );

  // Published and no open run: nothing beyond FR-UI-6 (the list) or the lesson itself (the page), but the G2 link.
  if (published && !openRun) return review ? <span className="compile-control">{review}</span> : null;

  const action = described ? described.action : state.failed && !published ? 'compile' : null;
  const fallback = source === 'list' && !published && (!known || state.failed) ? t('list.not_published') : null;
  const shownText = text ?? fallback;

  const start = (next: 'compile' | 'resume') => {
    setMode(next);
    setAlert(null);
    setOpen(true);
  };

  const submit = async () => {
    const what = submitAction(open, mode, run);
    if (what === 'skip' || inFlight.current) return;
    if (what === 'close') {
      setOpen(false); // the run left the state since the dialog opened: never start a new compile instead
      return;
    }
    inFlight.current = true;
    setBusy(true);
    setAlert(null);
    try {
      if (what === 'resume' && run) await api.resumeCompile(run.run_id);
      else await api.startCompile(lesson.lesson_id);
      setOpen(false);
      setFocusStatus(true);
      await refetchRun();
    } catch (e) {
      const outcome = postOutcome(e instanceof ApiError ? e.code : 'unknown', t);
      if (outcome.kind === 'notice') {
        setOpen(false);
        notify(outcome.code);
        await refetchRun();
      } else {
        setAlert(outcome.text);
        if (outcome.reloadList) void client.invalidateQueries({ queryKey: ['lessons'] });
      }
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };

  const cap = run ? money(run.cap_usd) : RUN_CAP_USD;
  return (
    <span className="compile-control">
      {published && openRun && (
        <Chip.Root size="sm" variant="outline" color="neutral">
          <Chip.Label>{t('compile.draft_chip')}</Chip.Label>
        </Chip.Root>
      )}
      {shownText && (
        <span ref={statusRef} tabIndex={-1} className="compile-status">
          {shownText}
        </span>
      )}
      {review}
      {expired && (
        <Button
          variant="ghost"
          color="neutral"
          size="sm"
          onClick={() => {
            restartWindow(client, state.windowKey);
            setRefreshed((n) => n + 1); // re-render now: the new window is not expired
            void client.refetchQueries({ queryKey: source === 'list' ? ['compiles'] : ['compile', lesson.lesson_id] });
          }}
        >
          {t('compile.refresh')}
        </Button>
      )}
      {action && (
        <Button variant="outline" color="neutral" size="sm" onClick={() => start(action === 'retry' ? 'resume' : 'compile')}>
          {action === 'retry' ? t('compile.retry') : t('compile.compile')}
        </Button>
      )}
      <Dialog.Root
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
          if (!next) setAlert(null);
        }}
      >
        <Dialog.Portal>
          <Dialog.Backdrop />
          <Dialog.Popup>
            <Dialog.Title>{t(mode === 'resume' ? 'compile.title_resume' : 'compile.title', { n: lesson.ordinal })}</Dialog.Title>
            <Dialog.Description lang={textLang(lesson.title)}>{lesson.title}</Dialog.Description>
            {mode === 'resume' && run ? (
              <>
                <p>{t('compile.spent_so_far', { spent: money(run.spent_usd), cap })}</p>
                <p>{t('compile.stops_at', { cap })}</p>
              </>
            ) : (
              <EstimateText lessonId={lesson.lesson_id} onEmpty={setEmpty} />
            )}
            {alert && (
              <p role="alert" className="compile-alert">
                {alert}
              </p>
            )}
            <div className="dialog-actions">
              <Dialog.Close>{t('compile.cancel')}</Dialog.Close>
              <Button disabled={busy || (mode === 'compile' && empty)} onClick={() => void submit()}>
                {mode === 'resume' ? t('compile.resume') : t('compile.compile')}
              </Button>
            </div>
          </Dialog.Popup>
        </Dialog.Portal>
      </Dialog.Root>
    </span>
  );
}

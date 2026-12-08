// The lesson view (WEB-NOTEBOOK FR-NOTEBOOK-1..3, 7, 9..11): cells by kind, grouped sources, open-question callouts,
// lab blocks with the CodeMirror editor (lazy; a plain text area until it loads), recall decks, the lesson contents
// with the current section, per-cell toolbars, the tutor panel's open state and the keyboard shortcuts. Kernel state
// comes from the controller (FR-NOTEBOOK-4..8).
import { Button } from '@acme/ui/button';
import { Dialog } from '@acme/ui/dialog';
import { Menu } from '@acme/ui/menu';
import {
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
} from 'react';
import { Code } from '../render/code';
import { Markdown } from '../render/markdown';
import { Output, type NbOutput } from '../render/outputs';
import { textLang, useT } from '../ui/i18n';
import { AskIcon, CopyIcon, MoreIcon, PlayIcon, WarningIcon } from '../ui/icons';
import en from './messages.en';
import { AnswerItem, type GradedItem } from './answer-controls';
import { DiagramSlot, diagramLang, graphOutcome, sourceWithoutDiagramFences, specOf, type SlotCell } from './diagram-slot';
import { RecallCard } from './RecallCard';
import { LessonSessionContext, type LessonSessionState } from './session-context';
import type { RevisionItem, SessionBody } from '../session/api';
import { useFocusOn } from '../session/focus';
import { gradedOf } from '../session/cells';
import { buildEvent, type LearnerEvent, type PostReply } from '../session/events';
import { GraphAnswer, type GraphItem } from '../diagram/GraphAnswer';
import type { Outcome } from '../diagram/diff';
import type { Pair } from '../diagram/spec';
import { collectCitations, lessonTitles, type Reference, type Titles } from './citations';
import { cellLabels, contentsEntries, isUnansweredOpen, type ContentsCell } from './contents';
import type { EditorHandle, EditorOptions } from './editor';
import type { CellRun, KernelController } from './kernel';
import { lessonLang } from './lang';

export interface NbCell {
  cell_type: string;
  id?: string;
  source: string | string[];
  metadata?: Record<string, unknown>;
  outputs?: Array<Record<string, unknown>>;
  execution_count?: number | null;
}
export interface Notebook {
  cells: NbCell[];
  metadata?: Record<string, unknown>;
}

/** The lazy CodeMirror chunk (FR-NOTEBOOK-9). */
export interface EditorModule {
  mountEditor: (host: HTMLElement, opts: EditorOptions) => EditorHandle;
}
export type EditorLoader = () => Promise<EditorModule>;
const defaultLoadEditor: EditorLoader = () => import('./editor');

/** WEB-MANAGE's parts of the lesson view (paired change, FR-MANAGE-4 and -9). */
export interface LessonExtras {
  /** Library Menu items appended to "More lesson actions", after Reset kernel… and Keyboard shortcuts. */
  menu?: ReactNode;
  /** A control in a cell's toolbar. */
  cell?: (cellId: string) => ReactNode;
  /** More of the contents column, given the cells' contents labels. */
  contents?: (labels: ReadonlyMap<string, string>) => ReactNode;
  /** A control in the lesson toolbar. */
  toolbar?: ReactNode;
  /** A panel after the cells, given the cells' contents labels. */
  after?: (labels: ReadonlyMap<string, string>) => ReactNode;
}

/** The tutor panel's state as the lesson view hands it to the `aside` (FR-NOTEBOOK-11, SRV-TUTOR FR-TUTOR-11). */
export interface PanelState {
  open: boolean;
  close: () => void;
}

/** Quiet labels (FR-NOTEBOOK-1): explanations, open questions, labs and recall cards are named otherwise; the
 * labels and the run states are `enum.kind.*` and `enum.state.*` in this area's catalogues (WEB-UI FR-UI-30). */
const QUIET_KINDS = new Set(['diagnostic', 'route', 'changed', 'erratum', 'tradeoff', 'notes']);

const COPIED_MS = 2000; // structural: long enough to read "Copied"

const text = (s: string | string[]): string => (Array.isArray(s) ? s.join('') : s);
const reader = (c: NbCell): Record<string, unknown> => {
  const r = c.metadata?.reader;
  return r && typeof r === 'object' ? (r as Record<string, unknown>) : {};
};
const kindOf = (c: NbCell): string | undefined => {
  const k = reader(c).kind;
  return typeof k === 'string' ? k : undefined;
};
const cellId = (c: NbCell, i: number) => c.id ?? `cell-${i}`;
const nonEmpty = (v: unknown): v is string => typeof v === 'string' && v.trim().length > 0;
/** A status in sentence case: first letter capitalised, `_` as a space (FR-NOTEBOOK-3). */
export const sentenceCase = (s: string): string => {
  const t = s.replaceAll('_', ' ');
  return t.charAt(0).toUpperCase() + t.slice(1);
};

/** Focus an in-page target after its link was followed (tabIndex -1 targets; FR-NOTEBOOK-11, WEB-UI FR-UI-11). */
export const focusHashTarget = (e: MouseEvent<HTMLAnchorElement>) => {
  const id = e.currentTarget.getAttribute('href')?.slice(1);
  const target = id ? document.getElementById(id) : null;
  if (target) window.setTimeout(() => target.focus({ preventScroll: true }), 0);
};

/** FR-NOTEBOOK-11 (review B4): shortcuts never fire from text fields, editors, dialogs or menus. */
const GUARDED_ROLES = new Set(['dialog', 'menu', 'alertdialog']);
const guarded = (node: EventTarget): boolean => {
  if (!(node instanceof Element)) return false;
  // A WEB-DIAGRAM canvas has focus: its keys are the diagram's (FR-NOTEBOOK-11 (b), CANVAS_ATTR).
  if (node.hasAttribute('data-diagram-canvas')) return true;
  const tag = node.tagName.toLowerCase();
  if (tag === 'textarea' || tag === 'input' || tag === 'select') return true;
  if ((node as HTMLElement).isContentEditable) return true;
  const ce = node.getAttribute('contenteditable');
  if (ce !== null && ce !== 'false') return true;
  return GUARDED_ROLES.has(node.getAttribute('role') ?? '');
};

/** Copies text and reports the outcome in a status line; "Copied" shows for COPIED_MS. */
const useCopy = () => {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle');
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const copy = async (value: string) => {
    window.clearTimeout(timer.current);
    try {
      await navigator.clipboard.writeText(value);
      setState('copied');
      timer.current = window.setTimeout(() => setState('idle'), COPIED_MS);
    } catch {
      setState('failed');
    }
  };
  return { state, copy };
};

function Sources({ refs }: { refs: Reference[] }) {
  const t = useT('notebook', en);
  if (refs.length === 0) return null;
  return (
    <div className="sources">
      <p className="sources-label" aria-hidden="true">
        {t('sources.label')}
      </p>
      {/* list-style none drops the list role in WebKit; role="list" restores it (FR-NOTEBOOK-2). */}
      <ol className="references" aria-label={t('sources.label')} role="list">
        {refs.map((r, i) => (
          <li key={i}>
            {r.kind === 'link' ? (
              <a href={r.href} rel="noopener noreferrer" target="_blank">
                {r.text}
              </a>
            ) : (
              <span>{r.text}</span>
            )}
            {r.retrieved ? <span className="muted">{t('sources.retrieved', { date: r.retrieved })}</span> : null}
          </li>
        ))}
      </ol>
    </div>
  );
}

interface LabProps {
  cell: NbCell;
  id: string;
  label: string;
  run: CellRun | undefined;
  controller: KernelController;
  resetting: boolean;
  loadEditor: EditorLoader;
  /** The lesson's language, set on the output area (WEB-UI FR-UI-32). */
  contentLang: string;
}

/** FR-NOTEBOOK-9: the lab block — header with the actions, the editor (or its fallback text area), the outputs. */
function LabBlock({ cell, id, label, run, controller, resetting, loadEditor, contentLang }: LabProps) {
  const t = useT('notebook', en);
  const original = text(cell.source);
  const [code, setCode] = useState(original);
  const [editorModule, setEditorModule] = useState<EditorModule | null>(null);
  const host = useRef<HTMLDivElement>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  const hadFocus = useRef(false);
  const handle = useRef<EditorHandle | null>(null);
  // WEB-NOTEBOOK FR-NOTEBOOK-16: a Run in a lesson session posts lab_run beside the execute request, which never waits for it.
  const lessonSession = useContext(LessonSessionContext);
  const runCell = (src: string) => {
    controller.run(id, src);
    const open = lessonSession.session;
    if (open !== null) {
      void lessonSession.postEvent(buildEvent('lab_run', { session_id: open.session_id, cell_id: id })).catch(() => undefined);
      // FR-SESSION-5: the lab run is the learner's last lab on the course (the resume pointer).
      lessonSession.onLabRun?.(id);
    }
  };
  const latest = useRef({ resetting, run: runCell });
  latest.current = { resetting, run: runCell };
  const { state: copyState, copy } = useCopy();
  const codeLabel = t('lab.code', { label });
  const hint = t('editor.hint');

  useEffect(() => {
    let live = true;
    loadEditor()
      .then((m) => {
        if (!live) return;
        // FR-NOTEBOOK-9 (code review): the user may be typing in the fallback; keep the text and the focus.
        hadFocus.current = document.activeElement !== null && document.activeElement === area.current;
        if (area.current) setCode(area.current.value);
        setEditorModule(m);
      })
      .catch(() => undefined); // the text area stays: a lab can always be edited and run
    return () => {
      live = false;
    };
  }, [loadEditor]);

  useEffect(() => {
    if (!editorModule || !host.current) return undefined;
    const h = editorModule.mountEditor(host.current, {
      doc: code,
      label: codeLabel,
      hint,
      onChange: (s) => setCode(s),
      onRun: (s) => {
        if (!latest.current.resetting) latest.current.run(s);
      },
    });
    handle.current = h;
    if (hadFocus.current) h.focus();
    return () => {
      h.destroy();
      handle.current = null;
    };
    // The editor is mounted once per loaded module; its text then lives in the editor.
  }, [editorModule]);

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Tab') {
      e.preventDefault();
      const el = e.currentTarget;
      const { selectionStart: s, selectionEnd: end } = el;
      const next = `${code.slice(0, s)}    ${code.slice(end)}`;
      setCode(next);
      el.value = next;
      el.setSelectionRange(s + 4, s + 4);
    } else if (e.key === 'Enter' && e.shiftKey) {
      e.preventDefault();
      if (!resetting) runCell(e.currentTarget.value);
    }
  };
  const revert = () => {
    setCode(original);
    handle.current?.setDoc(original);
  };
  const outputs = (run ? run.outputs : (cell.outputs ?? [])) as NbOutput[];
  const count = run ? run.executionCount : (cell.execution_count ?? null);
  const running = run?.state === 'running';
  const truncated = run?.notes.includes('output_truncated') ?? false;
  return (
    <div className="lab wide">
      <div className="lab-header">
        <span className="lab-title">{`Python · ${label}`}</span>
        <span className="muted exec-count">{count !== null ? `[${count}]` : ''}</span>
        <span role="status" className="muted run-state">
          {run && run.state !== 'idle' ? t.enum('state', run.state) : ''}
        </span>
        {run?.marker === 'timed_out' && run.state === 'running' && <span className="muted">{t('lab.timed_out')}</span>}
        <span className="lab-actions">
          <Button size="sm" variant="ghost" color="neutral" onClick={() => void copy(code)}>
            <CopyIcon />
            {copyState === 'copied' ? t('lab.copied') : t('lab.copy')}
          </Button>
          <Button size="sm" variant="ghost" color="neutral" disabled={code === original} onClick={revert}>
            {t('lab.revert')}
          </Button>
          {running && (
            <Button size="sm" variant="outline" color="neutral" onClick={() => controller.interrupt()}>
              {t('lab.interrupt')}
            </Button>
          )}
          <Button size="sm" disabled={resetting} title={t('lab.run_title')} onClick={() => runCell(code)}>
            <PlayIcon />
            {t('lab.run')}
          </Button>
        </span>
      </div>
      {editorModule ? (
        <div ref={host} className="lab-editor" />
      ) : (
        <textarea
          ref={area}
          aria-label={codeLabel}
          spellCheck={false}
          wrap="off"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          onKeyDown={onKey}
          rows={Math.max(3, code.split('\n').length + 1)}
        />
      )}
      {(outputs.length > 0 || truncated) && (
        // WEB-UI FR-UI-32: the output area carries the lesson's language; its cut note is chrome.
        <div className="outputs" lang={contentLang}>
          {outputs.map((o, i) => (
            <Output key={i} output={o} />
          ))}
          {truncated && (
            <p className="muted" lang={t.lang}>
              {t('lab.cut')}
            </p>
          )}
        </div>
      )}
      <span role="status" className="visually-hidden">
        {copyState === 'copied' ? t('lab.code_copied') : copyState === 'failed' ? t('copy.failed') : ''}
      </span>
    </div>
  );
}

const questionText = (q: unknown): string | null => {
  if (typeof q === 'string') return q;
  if (q && typeof q === 'object' && typeof (q as { text?: unknown }).text === 'string') return (q as { text: string }).text;
  return null;
};

/** WEB-NOTEBOOK FR-NOTEBOOK-14: the answer control of each graded item of a check cell, in a lesson session. */
/** A check cell's items in the lesson session (FR-NOTEBOOK-14, FR-NOTEBOOK-17): graded items through AnswerItem, a graph
 * item through GraphAnswer, whose submit posts the pairs and resolves with the server's outcome. */
function CheckControls({
  cellId,
  items,
  session,
  diagrams,
  lang,
}: {
  cellId: string;
  items: RevisionItem[];
  session: LessonSessionState;
  diagrams: readonly unknown[];
  lang: string;
}) {
  const open = session.session;
  if (open === null) return null;
  return (
    <>
      {items.map((raw, i) => {
        const serveId = serveIdOf(open, cellId, raw.item_id ?? raw.id ?? '');
        if (raw.answer?.type === 'graph') {
          const graph: GraphItem = {
            cell_id: cellId,
            item_id: raw.item_id ?? raw.id ?? '',
            answer: { type: 'graph', diagram: raw.answer.diagram as string, rel: raw.answer.rel as GraphItem['answer']['rel'] },
          };
          const submit = async (pairs: Pair[]): Promise<Outcome> => {
            const reply = await session.postEvent(
              buildEvent('answer', { session_id: open.session_id, cell_id: cellId, item_id: graph.item_id, response: pairs, serve_id: serveId }),
            );
            if (reply.status !== 'inserted' && reply.status !== 'duplicate') throw new Error(reply.status);
            return graphOutcome((reply.outcome ?? 'skipped') as 'correct' | 'wrong' | 'skipped');
          };
          return (
            <GraphAnswer
              key={`${cellId}-${i}`}
              item={graph}
              spec={specOf(diagrams, graph.answer.diagram)}
              lang={diagramLang(lang)}
              submit={submit}
            />
          );
        }
        const item = gradedOf(raw);
        return item === null ? null : (
          <AnswerItem
            key={`${cellId}-${i}`}
            revision={open.revision_sha256 ?? ''}
            cellId={cellId}
            serveId={serveId}
            session={open}
            item={item}
            postEvent={session.postEvent}
          />
        );
      })}
    </>
  );
}

/** FR-NOTEBOOK-10 (session revision): a question with `concepts` and `answer` is graded; in a lesson session its entry is
 * the answer control (FR-NOTEBOOK-14), elsewhere the question text. The list shows unless the source holds every question
 * and no question is graded in this session. */
function Questions({ r, source, lang, cellId, session }: { r: Record<string, unknown>; source: string; lang: string; cellId: string; session: LessonSessionState }) {
  const open = session.session;
  const questions = (Array.isArray(r.questions) ? r.questions : [])
    .map((q) => ({ raw: q, text: questionText(q) }))
    .filter((q): q is { raw: unknown; text: string } => !!q.text);
  // A graded question is one with its concepts and its answer (the schema's dependentRequired pair).
  const questionItem = (raw: unknown): GradedItem | null => {
    if (raw === null || typeof raw !== 'object') return null;
    const q = raw as { concepts?: unknown; answer?: unknown };
    return q.concepts === undefined || !q.answer ? null : gradedOf(raw as RevisionItem);
  };
  const graded = open === null ? [] : questions.map((q) => questionItem(q.raw));
  if (questions.length === 0) return null;
  if (questions.every((q) => source.includes(q.text)) && !graded.some((g) => g !== null)) return null;
  return (
    <ol className="questions" lang={lang}>
      {questions.map((q, i) => {
        const item = graded[i];
        return (
          <li key={i}>
            {open !== null && item ? (
              <AnswerItem revision={open.revision_sha256 ?? ''} cellId={cellId} session={open} item={item} postEvent={session.postEvent} />
            ) : (
              q.text
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** FR-NOTEBOOK-11: Copy (markdown cells) and Ask, in the tab order only while focus is inside the cell. */
function CellToolbar({
  source,
  markdown,
  active,
  onAsk,
  extra,
}: {
  source: string;
  markdown: boolean;
  active: boolean;
  onAsk?: (e: MouseEvent<HTMLButtonElement>) => void;
  extra?: ReactNode;
}) {
  const t = useT('notebook', en);
  const { state, copy } = useCopy();
  if (!markdown && !onAsk && !extra) return null;
  const tab = active ? 0 : -1;
  return (
    <div className="cell-toolbar">
      {markdown ? (
        <Button size="sm" variant="ghost" color="neutral" tabIndex={tab} aria-label={t('cell.copy')} onClick={() => void copy(source)}>
          <CopyIcon />
        </Button>
      ) : null}
      {onAsk ? (
        <Button size="sm" variant="ghost" color="neutral" tabIndex={tab} aria-label={t('cell.ask')} onClick={onAsk}>
          <AskIcon />
        </Button>
      ) : null}
      {extra}
      <span role="status" className="visually-hidden">
        {state === 'copied' ? t('cell.copied') : state === 'failed' ? t('copy.failed') : ''}
      </span>
    </div>
  );
}

interface CellProps {
  cell: NbCell;
  id: string;
  label: string | undefined;
  titles: Titles;
  run: CellRun | undefined;
  controller: KernelController;
  resetting: boolean;
  loadEditor: EditorLoader;
  active: boolean;
  onAsk?: ((id: string, e: MouseEvent<HTMLButtonElement>) => void) | undefined;
  className?: string;
  children?: ReactNode;
  /** The lesson's language for the cell's content nodes (WEB-UI FR-UI-32). */
  contentLang: string;
  /** WEB-MANAGE FR-MANAGE-9: the bookmark toggle in the cell's toolbar. */
  toolbarExtra?: ReactNode;
  /** The notebook's `metadata.reader.diagrams` (WEB-NOTEBOOK FR-NOTEBOOK-17): the specs a cell's diagram id names. */
  diagrams: readonly unknown[];
  /** A recall card in a deck: the deck's "Show all" disclosure (FR-NOTEBOOK-10), which a session's card follows too. */
  recallOpen?: boolean | undefined;
}

/** The open body's served row for a check item of this lesson (WEB-SESSION FR-SESSION-18): its serve id goes on the answer. */
const serveIdOf = (open: SessionBody, cellId: string, itemId: string): string | undefined =>
  open.served.find((s) => s.lesson_id === open.lesson_id && s.cell_id === cellId && s.item_id === itemId)?.serve_id;

function CellView({ cell, id, label, titles, run, controller, resetting, loadEditor, active, onAsk, className, children, contentLang, toolbarExtra, diagrams, recallOpen }: CellProps) {
  const t = useT('notebook', en);
  const lessonSession = useContext(LessonSessionContext);
  const r = reader(cell);
  const kind = kindOf(cell);
  const source = text(cell.source);
  // FR-NOTEBOOK-1 (b): the mermaid reader-diagram fence is not rendered here when the slot renders the diagram.
  const diagramId = typeof r.diagram === 'string' ? r.diagram : undefined;
  const shownSource = (kind === 'explain' || kind === 'tradeoff') && diagramId !== undefined ? sourceWithoutDiagramFences(source) : source;
  const kindLabel = kind && QUIET_KINDS.has(kind) ? t.enum('kind', kind) : undefined;
  const refs = kind && ['explain', 'changed', 'erratum', 'route'].includes(kind) ? collectCitations(r, titles, t) : [];
  const finding = r.finding && typeof r.finding === 'object' ? (r.finding as Record<string, unknown>) : {};
  const status = typeof r.status === 'string' ? r.status : 'open';
  const unanswered = kind === 'open' && r.status !== 'answered';
  const ask = onAsk ? (e: MouseEvent<HTMLButtonElement>) => onAsk(id, e) : undefined;
  let body: ReactNode;
  if (kind === 'lab') {
    body = (
      <LabBlock
        cell={cell}
        id={id}
        label={label ?? t('lab.default')}
        run={run}
        controller={controller}
        resetting={resetting}
        loadEditor={loadEditor}
        contentLang={contentLang}
      />
    );
  } else if (cell.cell_type === 'code') {
    body = <Code code={source} language="python" />;
  } else if (kind === 'open') {
    body = (
      <div className="callout" data-tone="warning">
        <p className="callout-title">
          <WarningIcon />
          <span>{t('open.title')}</span>
          {unanswered ? (
            <span className="chip" data-tone="warning">
              {t.maybe(`enum.status.${status}`, undefined, sentenceCase(status))}
            </span>
          ) : null}
        </p>
        {unanswered && finding.gate === 'G2' ? (
          <p className="muted callout-note">
            <span>{t('open.unconfirmed')}</span> <span lang={contentLang}>{String(finding.reason ?? '')}</span>
          </p>
        ) : null}
        <Markdown source={source} lang={contentLang} />
      </div>
    );
  } else if (kind === 'recall') {
    body =
      lessonSession.session !== null ? (
        <RecallCard
          card={{ cell_id: id, kind: 'recall', front: String(r.front ?? ''), back: String(r.back ?? '') }}
          session={lessonSession.session}
          postEvent={lessonSession.postEvent}
          open={recallOpen}
          lang={contentLang}
        />
      ) : (
        children
      );
  } else if (kind === 'notes' && !nonEmpty(source)) {
    body = <p className="muted">{t('notes.unsaved')}</p>;
  } else {
    body = (
      <>
        <Markdown source={shownSource} lang={contentLang} />
        {kind === 'diagnostic' && <Questions r={r} source={source} lang={contentLang} cellId={id} session={lessonSession} />}
        {kind === 'check' && lessonSession.session !== null ? (
          <CheckControls
            cellId={id}
            items={Array.isArray(r.items) ? (r.items as RevisionItem[]) : []}
            session={lessonSession}
            diagrams={diagrams}
            lang={contentLang}
          />
        ) : null}
      </>
    );
  }
  // WEB-NOTEBOOK FR-NOTEBOOK-17: the diagram slot after an explain or tradeoff cell that names a diagram; its role and
  // events come from the lesson session (none outside one).
  const slot = (
    <DiagramSlot
      cellId={id}
      cell={{ kind: kind ?? '', diagram: diagramId }}
      specs={diagrams}
      lang={diagramLang(contentLang)}
      roles={lessonSession.session?.diagram_roles ?? null}
      sessionId={lessonSession.session?.session_id ?? null}
      post={lessonSession.postEvent}
    />
  );
  return (
    <article className={className ?? 'cell'} data-cell-id={id} data-kind={kind} id={`cell-${id}`} tabIndex={-1}>
      {kind !== 'lab' ? (
        <CellToolbar source={source} markdown={cell.cell_type === 'markdown'} active={active} extra={toolbarExtra} {...(ask ? { onAsk: ask } : {})} />
      ) : null}
      {kindLabel && <p className="cell-kind">{kindLabel}</p>}
      {body}
      {kind === 'explain' || kind === 'tradeoff' ? slot : null}
      {kind === 'erratum' && typeof r.correction === 'string' && (
        <p className="correction">
          {t('erratum.correction')} <span lang={contentLang}>{r.correction}</span>
        </p>
      )}
      <Sources refs={refs} />
    </article>
  );
}

/** FR-NOTEBOOK-10: a run of adjacent recall cells as one deck with a show/hide-all toggle. */
function RecallDeck({
  cells,
  render,
  contentLang,
}: {
  cells: Array<{ cell: NbCell; id: string }>;
  render: (c: { cell: NbCell; id: string }, card: ReactNode, shown: boolean) => ReactNode;
  contentLang: string;
}) {
  const t = useT('notebook', en);
  const withBack = cells.filter(({ cell }) => nonEmpty(reader(cell).back)).map(({ id }) => id);
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  const allOpen = withBack.length > 0 && withBack.every((id) => open.has(id));
  const headingId = useId();
  return (
    <section className="recall-deck" aria-labelledby={headingId}>
      <div className="recall-deck-header">
        <h2 id={headingId}>{t('recall.heading', { count: cells.length })}</h2>
        {withBack.length > 0 ? (
          <Button size="sm" variant="ghost" color="neutral" onClick={() => setOpen(allOpen ? new Set() : new Set(withBack))}>
            {allOpen ? t('recall.hide_all') : t('recall.show_all')}
          </Button>
        ) : null}
      </div>
      <div className="recall-grid">
        {cells.map((c) => {
          const r = reader(c.cell);
          const source = text(c.cell.source);
          const card = (
            <>
              {nonEmpty(source) ? (
                <Markdown source={source} lang={contentLang} />
              ) : nonEmpty(r.front) ? (
                <p className="recall-front" lang={contentLang}>
                  {r.front}
                </p>
              ) : null}
              {nonEmpty(r.back) && (
                <details
                  className="recall-back"
                  open={open.has(c.id)}
                  onToggle={(e) => {
                    const isOpen = e.currentTarget.open;
                    setOpen((s) => {
                      if (s.has(c.id) === isOpen) return s;
                      const next = new Set(s);
                      if (isOpen) next.add(c.id);
                      else next.delete(c.id);
                      return next;
                    });
                  }}
                >
                  <summary>{t('recall.show')}</summary>
                  <p lang={contentLang}>{r.back}</p>
                </details>
              )}
            </>
          );
          return render(c, card, open.has(c.id));
        })}
      </div>
    </section>
  );
}

type Block = { type: 'cell'; cell: NbCell; id: string } | { type: 'deck'; cells: Array<{ cell: NbCell; id: string }> };

const blocksOf = (cells: NbCell[]): Block[] => {
  const blocks: Block[] = [];
  cells.forEach((cell, i) => {
    const id = cellId(cell, i);
    const last = blocks[blocks.length - 1];
    if (kindOf(cell) === 'recall') {
      if (last?.type === 'deck') last.cells.push({ cell, id });
      else blocks.push({ type: 'deck', cells: [{ cell, id }] });
    } else blocks.push({ type: 'cell', cell, id });
  });
  return blocks;
};

/** FR-NOTEBOOK-11: the contents entry whose target last passed the top 30% of the viewport. */
const useCurrentSection = (hrefs: string[]) => {
  const [current, setCurrent] = useState<string | null>(hrefs[0] ?? null);
  const key = hrefs.join('|');
  useEffect(() => {
    setCurrent(hrefs[0] ?? null);
    if (typeof IntersectionObserver !== 'function') return undefined;
    const targets = hrefs.map((h) => document.getElementById(h.slice(1))).filter((t): t is HTMLElement => t !== null);
    const order = new Map(targets.map((t, i) => [t, i]));
    const io = new IntersectionObserver(
      (entries) => {
        const passed = entries.filter((e) => e.isIntersecting).map((e) => e.target as HTMLElement);
        if (passed.length === 0) return;
        const last = passed.sort((a, b) => (order.get(a) ?? 0) - (order.get(b) ?? 0)).at(-1)!;
        setCurrent(`#${last.id}`);
      },
      { rootMargin: '0px 0px -70% 0px' },
    );
    for (const t of targets) io.observe(t);
    return () => io.disconnect();
    // `key` stands for `hrefs`, whose identity changes every render.
  }, [key]);
  return current;
};

export function LessonView({
  notebook,
  controller,
  aside,
  crumbs,
  loadEditor = defaultLoadEditor,
  extras,
}: {
  notebook: Notebook;
  controller: KernelController;
  /** WEB-MANAGE's additions (FR-MANAGE-4, -9; paired change): the lesson items of the "More lesson actions" menu, a
   * cell's bookmark toggle, the contents' bookmarks, a toolbar control and a panel after the cells. */
  extras?: LessonExtras | undefined;
  /** The tutor panel, shown with the focused cell's id and contents label and the panel's state (FR-TUTOR-11). */
  aside?: ((focusedCellId: string | null, focusedLabel: string | null, panel: PanelState) => ReactNode) | undefined;
  /** The breadcrumbs above the title (FR-NOTEBOOK-11); the route passes the library Breadcrumbs. */
  crumbs?: ReactNode;
  /** The CodeMirror chunk loader (FR-NOTEBOOK-9); tests and stories hold, fail or stub it. */
  loadEditor?: EditorLoader;
}) {
  const t = useT('notebook', en);
  const state = useSyncExternalStore(controller.subscribe, controller.getState, controller.getState);
  const [confirm, setConfirm] = useState(false);
  const [shortcuts, setShortcuts] = useState(false);
  const [focused, setFocused] = useState<string | null>(null);
  const [contentsOpen, setContentsOpen] = useState(false);
  const [tutorOpen, setTutorOpen] = useState(false);
  // WEB-NOTEBOOK FR-NOTEBOOK-16 and WEB-SESSION FR-SESSION-5: each lab that Run all starts is a lab run of the session.
  const runSession = useContext(LessonSessionContext);
  const runAllLabs = (labs: { id: string; code: string }[]) => {
    controller.runAll(labs);
    const open = runSession.session;
    if (open === null) return;
    for (const lab of labs) void runSession.postEvent(buildEvent('lab_run', { session_id: open.session_id, cell_id: lab.id })).catch(() => undefined);
    const last = labs.at(-1);
    if (last !== undefined) runSession.onLabRun?.(last.id);
  };
  // WEB-SESSION FR-SESSION-11: focus mode keeps the tutor panel on screen.
  const focusOn = useFocusOn();
  const panelOpen = tutorOpen || focusOn;
  const opener = useRef<HTMLElement | null>(null);
  const askButton = useRef<HTMLButtonElement>(null);
  const root = useRef<HTMLDivElement>(null);
  const navId = useId();
  const focusFrom = (target: EventTarget) => {
    const id = target instanceof Element ? target.closest('[data-cell-id]')?.getAttribute('data-cell-id') : null;
    if (id) setFocused(id);
  };
  const contentsCells = useMemo<ContentsCell[]>(
    () =>
      notebook.cells.map((c, i) => {
        const r = reader(c);
        return { cell_type: c.cell_type, id: cellId(c, i), source: text(c.source), kind: typeof r.kind === 'string' ? r.kind : undefined, status: r.status };
      }),
    [notebook],
  );
  const labels = useMemo(() => cellLabels(contentsCells, t), [contentsCells, t]);
  const titles = useMemo(() => lessonTitles(notebook.cells), [notebook]);
  const lang = useMemo(() => lessonLang(notebook), [notebook]);
  const blocks = useMemo(() => blocksOf(notebook.cells), [notebook]);
  const diagrams = useMemo<readonly unknown[]>(() => {
    const d = notebook.metadata?.reader && typeof notebook.metadata.reader === 'object' ? (notebook.metadata.reader as { diagrams?: unknown }).diagrams : undefined;
    return Array.isArray(d) ? d : [];
  }, [notebook]);
  const entries = contentsEntries(contentsCells, labels, aside !== undefined, t);
  // WEB-UI FR-UI-32: an entry named by a cell's heading is lesson text; the others (labs, decks, tutor) are chrome.
  const headingEntry = (href: string, label: string): boolean => {
    const c = contentsCells.find((x) => `#cell-${x.id}` === href);
    return c !== undefined && c.kind !== 'lab' && labels.get(c.id) === label;
  };
  const current = useCurrentSection(entries.filter((e) => e.href !== '#tutor').map((e) => e.href));
  const currentIndex = entries.findIndex((e) => e.href === current);
  const labs = notebook.cells.map((c, i) => ({ c, id: cellId(c, i) })).filter(({ c }) => kindOf(c) === 'lab');
  const open = contentsCells.filter(isUnansweredOpen);
  const title = notebook.metadata?.reader && typeof notebook.metadata.reader === 'object' ? (notebook.metadata.reader as { title?: unknown }).title : undefined;

  const openTutor = useCallback((from: HTMLElement | null) => {
    opener.current = from;
    setTutorOpen(true);
  }, []);
  const closeTutor = useCallback(() => {
    setTutorOpen(false);
    window.setTimeout(() => {
      // SRV-TUTOR FR-TUTOR-11 (code review B2): back to the opener, unless it cannot take focus (removed, or hidden
      // like the contents entry below 60rem); then the toolbar's "Ask the tutor".
      const o = opener.current;
      if (o && o.isConnected) o.focus();
      if (!o || document.activeElement !== o) askButton.current?.focus();
    }, 0);
  }, []);
  const askAbout = (id: string, e: MouseEvent<HTMLButtonElement>) => {
    const from = e.currentTarget;
    setFocused(id);
    openTutor(from);
  };

  // FR-NOTEBOOK-11: keyboard shortcuts, guarded (review B4); Escape closes the tutor from the page (FR-TUTOR-11).
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.defaultPrevented || e.ctrlKey || e.altKey || e.metaKey) return;
      if (e.composedPath().some(guarded)) return;
      if (e.key === 'Escape') {
        if (tutorOpen) closeTutor();
        return;
      }
      const cells = root.current ? ([...root.current.querySelectorAll('[data-cell-id]')] as HTMLElement[]) : [];
      if (e.code === 'KeyJ' || e.code === 'KeyK') {
        if (cells.length === 0) return;
        const active = document.activeElement instanceof Element ? document.activeElement.closest('[data-cell-id]') : null;
        const at = active ? cells.indexOf(active as HTMLElement) : -1;
        const next = e.code === 'KeyJ' ? Math.min(cells.length - 1, at + 1) : Math.max(0, at - 1);
        const target = cells[next]!;
        e.preventDefault();
        target.focus({ preventScroll: true });
        target.scrollIntoView?.({ block: 'start' });
      } else if (e.key === '?' || (e.code === 'Slash' && e.shiftKey)) {
        // `?`, also by its physical key: Shift+Slash types "," on a Russian layout.
        e.preventDefault();
        setShortcuts(true);
      } else if ((e.key === '/' || e.code === 'Slash') && aside) {
        // `/`, also by its physical key: Slash types "." on a Russian layout.
        e.preventDefault();
        openTutor(document.activeElement instanceof HTMLElement ? document.activeElement : null);
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [aside, tutorOpen, openTutor, closeTutor]);

  const renderCell = (cell: NbCell, id: string, extra: { className?: string; children?: ReactNode; recallOpen?: boolean } = {}) => (
    <CellView
      key={id}
      cell={cell}
      id={id}
      label={labels.get(id)}
      titles={titles}
      run={state.cells[id]}
      controller={controller}
      resetting={state.resetting}
      loadEditor={loadEditor}
      active={focused === id}
      onAsk={aside ? askAbout : undefined}
      contentLang={lang}
      toolbarExtra={extras?.cell?.(id)}
      diagrams={diagrams}
      {...extra}
    />
  );

  // WEB-UI FR-UI-32: the container holds chrome too, so it carries no lang; the lesson's language sits on the title,
  // the markdown blocks and the output areas, and the toolbar, menus and labels inherit the interface language.
  return (
    <div className="lesson" ref={root}>
      <header className="lesson-header">
        {crumbs}
        {typeof title === 'string' && <h1 lang={lang}>{title}</h1>}
        <div className="lesson-toolbar">
          {open.length > 0 && (
            <a className="chip findings-link" data-tone="warning" href={`#cell-${open[0]!.id}`} onClick={focusHashTarget}>
              {t('toolbar.findings', { count: open.length })}
            </a>
          )}
          {aside && (
            <Button ref={askButton} size="sm" variant="ghost" color="neutral" onClick={(e) => openTutor(e.currentTarget)}>
              <AskIcon />
              {t('toolbar.ask')}
            </Button>
          )}
          {extras?.toolbar}
          {entries.length > 0 && (
            <span className="contents-toggle">
              <Button
                size="sm"
                variant="ghost"
                color="neutral"
                aria-expanded={contentsOpen}
                aria-controls={navId}
                onClick={() => setContentsOpen((o) => !o)}
              >
                {t('contents.toggle')}
              </Button>
            </span>
          )}
          <div className="lesson-controls">
            {labs.length > 0 && (
              <Button
                size="sm"
                variant="ghost"
                color="neutral"
                disabled={state.resetting}
                onClick={() => runAllLabs(labs.map(({ c, id }) => ({ id, code: text(c.source) })))}
              >
                <PlayIcon />
                {t('toolbar.run_all')}
              </Button>
            )}
            {(state.connection === 'disconnected' || state.connection === 'unavailable') && (
              <Button size="sm" variant="outline" color="neutral" onClick={() => controller.retry()}>
                {t('toolbar.retry')}
              </Button>
            )}
            {state.resetFailed && !state.resetting && (
              <Button size="sm" variant="outline" color="danger" onClick={() => controller.reset()}>
                {t('toolbar.retry_reset')}
              </Button>
            )}
            <Menu.Root>
              <Menu.Trigger
                className="acme-button icon-button"
                data-variant="ghost"
                data-color="neutral"
                data-size="sm"
                aria-label={t('toolbar.more')}
              >
                <MoreIcon />
              </Menu.Trigger>
              <Menu.Portal>
                <Menu.Positioner align="end">
                  <Menu.Popup className="app-menu">
                    <Menu.Item className="menu-danger" disabled={state.resetting} onClick={() => setConfirm(true)}>
                      {t('menu.reset')}
                    </Menu.Item>
                    <Menu.Item onClick={() => setShortcuts(true)}>{t('menu.shortcuts')}</Menu.Item>
                    {extras?.menu}
                  </Menu.Popup>
                </Menu.Positioner>
              </Menu.Portal>
            </Menu.Root>
          </div>
        </div>
      </header>
      {entries.length > 0 && (
        <nav id={navId} className="lesson-contents" aria-label={t('contents.label')} data-open={contentsOpen}>
          <p className="contents-label" aria-hidden="true">
            {t('contents.toggle')}
          </p>
          <ol role="list">
            {entries.map((e, i) => (
              <li key={`${e.href}:${e.label}`}>
                <a
                  href={e.href}
                  aria-current={i === currentIndex ? 'location' : undefined}
                  onClick={(ev) => {
                    setContentsOpen(false);
                    if (e.href === '#tutor') {
                      ev.preventDefault();
                      openTutor(ev.currentTarget);
                    } else focusHashTarget(ev);
                  }}
                >
                  {headingEntry(e.href, e.label) ? <span lang={textLang(e.label)}>{e.label}</span> : e.label}
                </a>
              </li>
            ))}
          </ol>
          {extras?.contents?.(labels)}
        </nav>
      )}
      <div className="cells" onFocusCapture={(e) => focusFrom(e.target)} onClickCapture={(e) => focusFrom(e.target)}>
        {blocks.map((b) =>
          b.type === 'deck' ? (
            <RecallDeck
              key={`deck-${b.cells[0]!.id}`}
              cells={b.cells}
              contentLang={lang}
              render={({ cell, id }, card, shown) => renderCell(cell, id, { className: 'cell recall-card', children: card, recallOpen: shown })}
            />
          ) : (
            renderCell(b.cell, b.id)
          ),
        )}
      </div>
      {extras?.after?.(labels)}
      {aside && (
        // A complementary landmark for the tutor panel (WEB-SESSION FR-SESSION-11 keeps it in focus mode).
        <aside className="lesson-aside" data-open={panelOpen} aria-label={t('contents.tutor')}>
          {aside(focused, focused ? (labels.get(focused) ?? null) : null, { open: panelOpen, close: closeTutor })}
        </aside>
      )}
      <Dialog.Root open={confirm} onOpenChange={setConfirm}>
        <Dialog.Portal>
          <Dialog.Backdrop />
          <Dialog.Popup>
            <Dialog.Title>{t('reset.title')}</Dialog.Title>
            <Dialog.Description>{t('reset.body')}</Dialog.Description>
            <div className="dialog-actions">
              <Dialog.Close>{t('reset.cancel')}</Dialog.Close>
              <Button
                color="danger"
                onClick={() => {
                  setConfirm(false);
                  controller.reset();
                }}
              >
                {t('reset.confirm')}
              </Button>
            </div>
          </Dialog.Popup>
        </Dialog.Portal>
      </Dialog.Root>
      <Dialog.Root open={shortcuts} onOpenChange={setShortcuts}>
        <Dialog.Portal>
          <Dialog.Backdrop />
          <Dialog.Popup>
            <Dialog.Title>{t('shortcuts.title')}</Dialog.Title>
            <dl className="shortcuts">
              <dt>
                <kbd>j</kbd> / <kbd>k</kbd>
              </dt>
              <dd>{t('shortcuts.move')}</dd>
              <dt>
                <kbd>/</kbd>
              </dt>
              <dd>{t('shortcuts.ask')}</dd>
              <dt>
                <kbd>?</kbd>
              </dt>
              <dd>{t('shortcuts.list')}</dd>
              <dt>
                <kbd>f</kbd>
              </dt>
              <dd>{t('shortcuts.focus')}</dd>
              <dt>
                <kbd>Shift+Enter</kbd>
              </dt>
              <dd>{t('shortcuts.run')}</dd>
              <dt>
                <kbd>Ctrl+Enter</kbd> {t('shortcuts.or')} <kbd>⌘+Enter</kbd>
              </dt>
              <dd>{t('shortcuts.send')}</dd>
              <dt>
                <kbd>Escape</kbd>
              </dt>
              <dd>{t('shortcuts.close_panel')}</dd>
            </dl>
            <div className="dialog-actions">
              <Dialog.Close>{t('shortcuts.close')}</Dialog.Close>
            </div>
          </Dialog.Popup>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}

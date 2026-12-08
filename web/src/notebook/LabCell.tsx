// WEB-NOTEBOOK FR-NOTEBOOK-16 (and FR-NOTEBOOK-5 as revised): a Run of a lab cell in a lesson session posts `lab_run` with
// the cell's id. The execute request is queued at once and never waits for the post; a failed post goes to the session's
// queue (WEB-SESSION FR-SESSION-15) and changes no cell state.
import { useState } from 'react';
import { buildEvent, type PostReply, type LearnerEvent } from '../session/events';
import { useT } from '../ui/i18n';
import en from './messages.en';

export interface LabCellProps {
  cell: { cell_id: string; kind: string; source: string };
  session: { session_id: string } | null;
  postEvent: (event: LearnerEvent) => Promise<PostReply>;
  /** The session's post queue (a failed post waits there). */
  queue?: { enqueue: (event: { id?: string }) => unknown } | undefined;
  execute: () => void;
}

export function LabCell({ cell, session, postEvent, queue, execute }: LabCellProps) {
  const t = useT('notebook', en);
  const [running, setRunning] = useState(false);

  const run = () => {
    // The execute request goes first; the post runs beside it.
    setRunning(true);
    execute();
    if (session === null) return;
    const event = buildEvent('lab_run', { session_id: session.session_id, cell_id: cell.cell_id });
    postEvent(event).catch(() => queue?.enqueue(event));
  };

  return (
    <div className="lab-cell" data-cell-id={cell.cell_id}>
      <button type="button" onClick={run}>
        {t('lab.run')}
      </button>
      <p role="status">{running ? t('lab.running') : t('lab.idle')}</p>
    </div>
  );
}

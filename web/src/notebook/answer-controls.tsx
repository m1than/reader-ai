// WEB-NOTEBOOK FR-NOTEBOOK-14 (answer_controls_revision): the answer control of one graded item, by type. It is the
// same control in a lesson view, in a served check, in a review view, so WEB-SESSION renders it outside a lesson too.
// No key of the item reaches the DOM before the attempt (INV-NOTEBOOK-4); `self` shows its key on "Show the answer".
// Each attempt posts one `answer` event with the item's serve id when the session's open body lists the item.
import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { errorKey } from '../session/codes';
import { buildEvent, type LearnerEvent, type PostReply } from '../session/events';
import en from './messages.en';
import sessionEn from '../session/messages.en';
import { useT } from '../ui/i18n';

export interface GradedItem {
  item_id: string;
  /** choice, number, exact or self (a served check's type may be read from the wire before the revision loads). */
  type: string;
  text: string;
  options?: readonly string[] | undefined;
  correct?: number | undefined;
  key?: string | undefined;
}

export interface AnswerItemProps {
  /** The revision the item comes from (its sha256). */
  revision: string;
  cellId: string;
  serveId?: string | undefined;
  /** The open session, or null: outside a session no control renders. */
  session: { session_id: string } | null;
  item: GradedItem;
  postEvent: (event: LearnerEvent) => Promise<PostReply>;
  /** Focus the number or exact field on mount (the home's first review item). */
  autoFocus?: boolean | undefined;
  /** Called with the attempt's outcome once it is known (the review view shows Next after it). */
  onOutcome?: ((outcome: Outcome) => void) | undefined;
}

/** Text length as the server counts it: Unicode code points (Python `len`). */
const codePoints = (s: string): number => [...s].length;
const TEXT_MAX = 200;

export type Outcome = 'correct' | 'wrong' | 'skipped' | 'refused' | 'failed';

export function AnswerItem(props: AnswerItemProps) {
  const { cellId, serveId, session, item, postEvent, autoFocus = false, onOutcome } = props;
  const t = useT('notebook', en);
  const ts = useT('session', sessionEn);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [refusal, setRefusal] = useState('');
  const [busy, setBusy] = useState(false);
  const [focusIndex, setFocusIndex] = useState(0);
  const [number, setNumber] = useState('');
  const [text, setText] = useState('');
  const [revealed, setRevealed] = useState(false);
  const options = useRef<(HTMLButtonElement | null)[]>([]);
  const outcomeLine = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    if (outcome !== null) outcomeLine.current?.focus();
  }, [outcome]);

  if (session === null) return <p>{item.text}</p>;

  const send = async (response: unknown, extra: Record<string, unknown> = {}): Promise<void> => {
    if (busy) return;
    setBusy(true);
    setRefusal('');
    const result = await postEvent(
      buildEvent('answer', { session_id: session.session_id, cell_id: cellId, item_id: item.item_id, response, serve_id: serveId, ...extra }),
    );
    setBusy(false);
    let next: Outcome;
    // A post that gives no reply is not sent: the attempt waits in the queue's terms (the outcome line says so).
    if (!result) {
      next = 'failed';
    } else if (result.status === 'refused') {
      setRefusal(ts(errorKey(result.code ?? 'generic')));
      next = 'refused';
    } else if (result.status === 'failed') {
      next = 'failed';
    } else {
      next = result.outcome === 'correct' || result.outcome === 'wrong' ? result.outcome : 'skipped';
    }
    setOutcome(next);
    onOutcome?.(next);
  };

  const refuse = (message: string) => setRefusal(message);

  const submitNumber = () => {
    if (number.trim() === '') return refuse(t('answer.blank'));
    void send(Number(number));
  };

  const submitExact = () => {
    if (codePoints(text) > TEXT_MAX) return refuse(t('answer.too_long'));
    void send(text);
  };

  const submitSelf = (verdict: 'correct' | 'wrong') => {
    if (codePoints(text) > TEXT_MAX) return refuse(t('answer.too_long'));
    // The verdict always carries the field's text, the empty string when nothing was typed (never null).
    void send(text, { self_verdict: verdict });
  };

  const onOptionKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const n = item.options?.length ?? 0;
    const next = {
      ArrowDown: (focusIndex + 1) % n,
      ArrowRight: (focusIndex + 1) % n,
      ArrowUp: (focusIndex - 1 + n) % n,
      ArrowLeft: (focusIndex - 1 + n) % n,
      Home: 0,
      End: n - 1,
    }[event.key];
    if (next === undefined || n === 0) return;
    event.preventDefault();
    setFocusIndex(next);
    options.current[next]?.focus();
  };

  const machineKey = item.type === 'choice' ? item.options?.[item.correct ?? -1] : item.key;
  const showKey = outcome !== null && machineKey !== undefined;
  const line =
    outcome === null
      ? ''
      : outcome === 'refused' || outcome === 'failed'
        ? (refusal || t('answer.outcome.failed'))
        : t(`answer.outcome.${outcome}`);

  return (
    <div className="answer-item">
      <p>{item.text}</p>
      {item.type === 'choice' ? (
        <div role="toolbar" aria-label={item.text} onKeyDown={onOptionKey} className="answer-options">
          {(item.options ?? []).map((option, i) => (
            <button
              key={option}
              type="button"
              ref={(el) => {
                options.current[i] = el;
              }}
              tabIndex={i === focusIndex ? 0 : -1}
              disabled={busy}
              onClick={() => void send(i)}
            >
              {option}
            </button>
          ))}
        </div>
      ) : null}
      {item.type === 'number' ? (
        <div className="answer-field">
          <label>
            {t('answer.number_field')}
            <input
              type="number"
              autoFocus={autoFocus}
              value={number}
              onChange={(e) => setNumber(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') submitNumber();
              }}
            />
          </label>
          <button type="button" onClick={submitNumber} disabled={busy}>
            {t('answer.check')}
          </button>
        </div>
      ) : null}
      {item.type === 'exact' ? (
        <div className="answer-field">
          <label>
            {t('answer.exact_field')}
            <input
              type="text"
              autoFocus={autoFocus}
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') submitExact();
              }}
            />
          </label>
          <button type="button" onClick={submitExact} disabled={busy}>
            {t('answer.check')}
          </button>
        </div>
      ) : null}
      {item.type === 'self' ? (
        <div className="answer-field">
          <label>
            {t('answer.self_field')}
            <input type="text" value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          {revealed ? (
            <>
              <p>
                {t('answer.key_label')} <span className="answer-key">{item.key}</span>
              </p>
              <button type="button" onClick={() => submitSelf('correct')} disabled={busy}>
                {t('answer.right')}
              </button>
              <button type="button" onClick={() => submitSelf('wrong')} disabled={busy}>
                {t('answer.wrong')}
              </button>
            </>
          ) : (
            <button type="button" onClick={() => setRevealed(true)}>
              {t('answer.show')}
            </button>
          )}
        </div>
      ) : null}
      <button type="button" onClick={() => void send(null)} disabled={busy}>
        {t('answer.skip')}
      </button>
      {refusal && outcome === null ? <p role="alert">{refusal}</p> : null}
      {/* Rendered once the attempt has an outcome: an empty status is zero-size and hides the first answer's line. */}
      {/* Rendered once the attempt has an outcome: an empty status is zero-size and hides the first answer's line. */}
      {outcome !== null ? (
        <p role="status" tabIndex={-1} ref={outcomeLine}>
          {line}
        </p>
      ) : null}
      {showKey && item.type !== 'self' ? (
        <p>
          {t('answer.key_label')} <span className="answer-key">{machineKey}</span>
        </p>
      ) : null}
    </div>
  );
}

// WEB-NOTEBOOK FR-NOTEBOOK-15: a recall card's rating buttons after its disclosure opens (four ratings, the first takes focus).
// A rating posts `recall_rating` for the card's cell in the session (WEB-SESSION FR-SESSION-3) and is announced in a polite
// status region. No rating control appears without a session.
import { useEffect, useRef, useState } from 'react';
import { buildEvent, type LearnerEvent, type PostReply } from '../session/events';
import { RATINGS, type Rating } from '../session/entry';
import sessionEn from '../session/messages.en';
import { useT } from '../ui/i18n';
import en from './messages.en';

export interface RecallCardProps {
  card: { cell_id: string; kind: string; front: string; back: string };
  session: { session_id: string } | null;
  postEvent: (event: LearnerEvent) => Promise<PostReply>;
}

export function RecallCard({ card, session, postEvent }: RecallCardProps) {
  const t = useT('notebook', en);
  const ts = useT('session', sessionEn);
  const [open, setOpen] = useState(false);
  const [rated, setRated] = useState<Rating | null>(null);
  const first = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (open && session !== null) first.current?.focus();
  }, [open, session]);

  const rate = (rating: Rating) => {
    if (session === null) return;
    setRated(rating);
    void postEvent(buildEvent('recall_rating', { session_id: session.session_id, cell_id: card.cell_id, rating }));
  };

  return (
    <div className="recall-card" data-cell-id={card.cell_id}>
      <p>{card.front}</p>
      {open ? <p>{card.back}</p> : <button type="button" onClick={() => setOpen(true)}>{t('recall.show')}</button>}
      {open && session !== null ? (
        <div role="group" aria-label={t('recall.rate')}>
          {RATINGS.map((rating, i) => (
            <button key={rating} type="button" ref={i === 0 ? first : undefined} onClick={() => rate(rating)} disabled={rated !== null}>
              {ts(`recall.rating.${rating}`)}
            </button>
          ))}
        </div>
      ) : null}
      <p role="status">{rated === null ? '' : t('recall.rated', { rating: ts(`recall.rating.${rated}`) })}</p>
    </div>
  );
}

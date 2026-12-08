// WEB-SESSION FR-SESSION-6: the recall step of the home. The front shows inline; the reveal opens one lesson session on the
// card's lesson; a rating is the first study action (recall_rating, in that session). A rating given before the open
// body arrives is posted once it arrives.
import { useEffect, useRef, useState } from 'react';
import { useT } from '../ui/i18n';
import { buildEvent, type LearnerEvent, type PostResult } from './events';
import en from './messages.en';

export const RATINGS = ['again', 'hard', 'good', 'easy'] as const;
export type Rating = (typeof RATINGS)[number];

export interface RecallCard {
  lesson_id: string;
  cell_id: string;
  front: string;
  back: string;
}

export interface RecallEntryProps {
  card: RecallCard;
  /** The course the card belongs to (the home's course). */
  courseId: string;
  openLesson: (lessonId: string) => Promise<{ session_id: string }>;
  postEvent: (event: LearnerEvent) => Promise<PostResult>;
  /** Called after a rating is posted, so the home reads its inputs again (FR-SESSION-6). */
  onRated?: (result: PostResult) => void;
}

export function RecallEntry(props: RecallEntryProps) {
  const { card, openLesson, postEvent, onRated } = props;
  const t = useT('session', en);
  const [revealed, setRevealed] = useState(false);
  const [rated, setRated] = useState<Rating | null>(null);
  const session = useRef<Promise<string> | null>(null);
  const firstRating = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (revealed) firstRating.current?.focus();
  }, [revealed]);

  const reveal = () => {
    setRevealed(true);
    if (session.current === null) session.current = openLesson(card.lesson_id).then((s) => s.session_id);
  };

  const rate = (rating: Rating) => {
    setRated(rating);
    const opened = session.current ?? Promise.resolve('');
    void opened.then(async (sessionId) => {
      const result = await postEvent(buildEvent('recall_rating', { session_id: sessionId, cell_id: card.cell_id, rating }));
      onRated?.(result);
    });
  };

  return (
    <section aria-label={t('recall.region')} className="recall-entry">
      <p className="recall-front">{card.front}</p>
      {revealed ? (
        <>
          <p className="recall-back">{card.back}</p>
          <div role="group" aria-label={t('recall.rate')} className="recall-ratings">
            {RATINGS.map((rating, i) => (
              <button key={rating} type="button" ref={i === 0 ? firstRating : undefined} onClick={() => rate(rating)} disabled={rated !== null}>
                {t(`recall.rating.${rating}`)}
              </button>
            ))}
          </div>
        </>
      ) : (
        <button type="button" onClick={reveal}>
          {t('recall.show')}
        </button>
      )}
      <p role="status" className="visually-hidden">
        {rated === null ? '' : t('recall.rated', { rating: t(`recall.rating.${rated}`) })}
      </p>
    </section>
  );
}

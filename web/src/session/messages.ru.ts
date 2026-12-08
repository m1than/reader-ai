// WEB-SESSION FR-SESSION-17: the session's Russian copy, reached only through import() (the area's loader). `errors`
// is not enumerable, as in messages.en.ts.
import { ERROR_CODES } from './codes';

const flat: Readonly<Record<string, string>> = {
  // recall (FR-SESSION-6, FR-SESSION-7)
  'recall.title': 'Повторение',
  'recall.region': 'Карточка повторения',
  'recall.show': 'Показать ответ',
  'recall.rate': 'Оцените карточку',
  'recall.rating.again': 'Снова',
  'recall.rating.hard': 'Трудно',
  'recall.rating.good': 'Хорошо',
  'recall.rating.easy': 'Легко',
  'recall.rated': 'Оценка: {rating}.',
  'recall.counts': 'К повторению: {due}. Повторено сегодня: {reviewed}.',
  'recall.empty': 'Сегодня к повторению ничего нет.',
  'recall.next_due': 'Следующая карточка — {date}.',
  'recall.done_for_now': 'На сейчас больше ничего нет.',
  // home (FR-SESSION-4, FR-SESSION-5)
  'home.region': 'Следующий шаг',
  'home.loading': 'Загружаем следующий шаг',
  'home.step.recall': 'Пора повторить карточку.',
  'home.step.review': 'Повторение темы: {title}',
  'home.step.resume': 'Продолжить с места остановки',
  'home.step.none': 'Ни один урок пока не опубликован.',
  'home.step.none.owner': 'Импортируйте материал, чтобы создать первый урок.',
  'home.button.recall': 'Начать повторение',
  'home.button.review': 'Начать повторение темы',
  'home.button.resume': 'Продолжить',
  'home.button.import': 'Перейти к импорту',
  'home.minutes': '{minutes} мин',
  'home.two_minute': 'Версия на две минуты, {minutes} мин',
  'home.secondary': 'Другие страницы занятий',
  'home.link.recall': 'Повторение',
  'home.link.progress': 'Прогресс',
  'home.link.habit': 'Привычка',
  'home.link.lessons': 'Уроки',
  'error.session_unknown': 'Это учебная сессия завершена или не найдена. Начните снова с урока.',
  'error.session_ended': 'Эта сессия завершена. Следующий ответ начнёт новую.',
  'error.session_full': 'В этой сессии слишком много действий. Закройте её и начните новую.',
  'error.item_unknown': 'Этого задания больше нет в уроке, поэтому оно пропущено.',
  'error.lesson_unknown': 'Этот урок недоступен.',
  'error.route_unknown': 'Это повторение больше не предлагается.',
  'error.statement_unknown': 'Это утверждение больше недоступно.',
  'error.detail_too_large': 'Ответ слишком длинный для отправки.',
  'error.event_invalid': 'Это действие не удалось записать.',
  'error.body_invalid': 'Проверьте выделенные поля и попробуйте снова.',
  'error.too_many_events': 'Слишком много действий сразу. Попробуйте снова.',
  'error.course_invalid': 'Этот курс недействителен.',
  'error.days_invalid': 'Этот период недействителен.',
  'error.course_unknown': 'Здесь нет курса.',
  'error.generic': 'Что-то пошло не так. Попробуйте снова.',
};

const ru: Readonly<Record<string, string>> & { readonly errors: Readonly<Record<string, string>> } = Object.defineProperty(
  { ...flat },
  'errors',
  { value: Object.fromEntries([...ERROR_CODES, 'generic'].map((code) => [code, flat[`error.${code}`] ?? ''])), enumerable: false },
) as Readonly<Record<string, string>> & { readonly errors: Readonly<Record<string, string>> };

export default ru;

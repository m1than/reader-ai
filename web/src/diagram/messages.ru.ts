// WEB-DIAGRAM interface copy (WEB-UI FR-UI-30): Russian, reached only through the runtime's import().
import type { Translation } from '../ui/i18n';
import type en from './messages.en';

const ru: Translation<typeof en> = {
  loading: 'Загружаем схему…',
  invalid: 'Эту схему нельзя показать.',
  load_failed: 'Не удалось загрузить схему.',
  as_text: 'Схема текстом',
  name_prefix: 'Схема: ',
  show: 'Показать схему',
  check: 'Проверить',
  submit: 'Отправить',
  submit_anyway: 'Всё равно отправить',
  cancel: 'Продолжить рисовать',
  send_failed: 'Не удалось отправить ответ.',
  'count.loose_arrows': { one: '{count} стрелка не соединена', few: '{count} стрелки не соединены', many: '{count} стрелок не соединены', other: '{count} стрелки не соединены' },
  'count.undirected': { one: 'У {count} стрелки нет одного направления', few: 'У {count} стрелок нет одного направления', many: 'У {count} стрелок нет одного направления', other: 'У {count} стрелки нет одного направления' },
  'count.free_texts': { one: '{count} надпись вне блока', few: '{count} надписи вне блока', many: '{count} надписей вне блока', other: '{count} надписи вне блока' },
  'count.new_shapes': { one: '{count} новая фигура не оценивается', few: '{count} новые фигуры не оцениваются', many: '{count} новых фигур не оцениваются', other: '{count} новой фигуры не оцениваются' },
  confirm: 'Часть пометок не войдёт в ответ. Засчитываются только стрелки между данными блоками.',
  'form.legend': 'Стрелки с клавиатуры',
  'form.from': 'Откуда',
  'form.to': 'Куда',
  'form.add': 'Добавить стрелку',
  'form.remove': 'Удалить {from} → {to}',
  'form.empty': 'Стрелок пока нет.',
  'form.list': 'Ваши стрелки',
  'blank.field': 'Пропущенная подпись рядом с {neighbours}',
  'blank.field_alone': 'Пропущенная подпись {name}',
  'blank.correct': 'Верно: {label}',
  'blank.expected': 'Ожидалось: {label}',
  reference: 'Эталонная схема',
  'result.counts': 'пропущено {missing}, обратных {reversed}, лишних {extra}',
  'result.correct': 'Верно.',
  'result.incorrect': 'Не совсем. Сравните с эталоном.',
  'result.skipped': 'Стрелки не отправлены.',
  'refused.pair_unknown_node': 'Стрелка указывает на блок, которого нет в задании.',
  'refused.pair_self_loop': 'Стрелка начинается и кончается в одном блоке.',
  'refused.pairs_too_many': 'Слишком много стрелок: не больше {max}.',
};

export default ru;

// WEB-SESSION FR-SESSION-12: the habit setup's text rules, mirroring SRV-HABIT's checks (habit/intention.py `checked`): NFC;
// trimmed at both ends of the characters for which Python's str.isspace() is true (not JavaScript's trim(), which also
// strips U+FEFF and keeps U+001C to U+001F); the length in code points; and no character of General_Category Cc, Cf, Cs,
// Co, Zl or Zp (REF-SESSION-9). Zs is allowed. The code points are listed by number, so no separator character sits in
// the source.

/** Python's str.isspace() for the code points the server's trim removes: 9-13, 28-32, 133, 160, 5760, 8192-8202,
 * 8232, 8233, 8239, 8287, 12288. */
const PY_SPACE = new Set<number>([
  9, 10, 11, 12, 13, 28, 29, 30, 31, 32, 133, 160, 5760,
  ...Array.from({ length: 11 }, (_, i) => 8192 + i),
  8232, 8233, 8239, 8287, 12288,
]);

/** The text as the server keeps it after its trim (NFC, then Python's isspace at both ends). */
export const trimPy = (s: string): string => {
  const cps = [...s];
  let a = 0;
  let b = cps.length;
  while (a < b && PY_SPACE.has(cps[a]!.codePointAt(0)!)) a++;
  while (b > a && PY_SPACE.has(cps[b - 1]!.codePointAt(0)!)) b--;
  return cps.slice(a, b).join('');
};

/** The categories SRV-HABIT refuses (REF-SESSION-9). */
const REFUSED = /[\p{Cc}\p{Cf}\p{Cs}\p{Co}\p{Zl}\p{Zp}]/u;

/** The cleaned text of a habit field, or null when it is refused (too long, a refused character) or empty after trimming. */
export const checkedHabitText = (text: string, max: number, _field: string): string | null => {
  const cleaned = trimPy(text.normalize('NFC'));
  if (cleaned === '' || REFUSED.test(cleaned)) return null;
  return [...cleaned].length <= max ? cleaned : null;
};

/** Whether an optional field is empty: nothing is left after the server's trim (U+FEFF is not a space, so it is not). */
export const isEmptyHabitText = (text: string): boolean => trimPy(text.normalize('NFC')) === '';

/** SRV-HABIT's cue time: 24-hour HH:MM (FR-HABIT-2). */
export const isCueTime = (value: string): boolean => /^([01][0-9]|2[0-3]):[0-5][0-9]$/.test(value);

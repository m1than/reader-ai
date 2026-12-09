// The scans of WEB-UI FR-UI-9 (as revised, `data_url_revision`), pure functions over text. Used by the build test
// (web/src/app/build.test.ts) and by WEB-DIAGRAM FR-DIAGRAM-14's request oracle (e2e/web/diagram/lib.ts); no shipped
// module imports this file. Node's type stripping runs it as it is, so no enum or parameter property here.

/** One position of `data:` in a build file, with the text from there (whitespace removed, quotes read as `"`). */
export interface Site {
  at: number;
  text: string;
}

const WINDOW = 120;

/** Whitespace removed, every quote or backtick read as a double quote: the form a row's literal is compared in. */
export const normalise = (s: string): string => s.replace(/\s+/g, '').replace(/['`]/g, '"');

// (A) after `url(`, optional whitespace and an optional quote; (B) after a quote or backtick and followed by a MIME
// type `type/subtype` of any type; (C) after a backtick and followed by `${` (a run-time type).
// Case-insensitive (the scheme is), and (B) also takes a data URL with no MIME type (`data:,x`, `data:;base64,x`).
const SCANS: readonly RegExp[] = [
  /url\(\s*["']?(?=data:)/gi,
  /["'`](?=data:(?:[a-z0-9.+-]+\/[a-z0-9.+-]+|[;,]))/gi,
  /`(?=data:\$\{)/gi,
];

/** The sites of scans A, B and C: a position found by two scans counts once. */
export const sites = (text: string): Site[] => {
  const at = new Set<number>();
  for (const re of SCANS) for (const m of text.matchAll(re)) at.add(m.index + m[0].length);
  return [...at].sort((a, b) => a - b).map((p) => ({ at: p, text: normalise(text.slice(p, p + WINDOW)) }));
};

/** Scan (D): a bare `data:` string, a quote, `data:` and the same quote (a scheme compare, not a URL). */
export const bareStrings = (text: string): number => [...text.matchAll(/(["'`])data:\1/gi)].length;

/** A site belongs to a row when its text starts with the row's literal. */
export const matchesLiteral = (site: Site, literal: string): boolean => site.text.startsWith(normalise(literal));

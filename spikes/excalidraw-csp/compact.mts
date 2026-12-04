// Spike excalidraw-csp: keeps result.json small enough to commit. Every list of violations, reports and console
// messages becomes counts by kind plus up to 3 examples; numbers used by the pass rule are unchanged (the counts are
// the lengths of the full lists). run.mts writes through it; `node compact.mts <result.json>...` compacts in place.
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

type Rec = Record<string, unknown>;
const EXAMPLES = 3;

const group = <T,>(xs: readonly T[], key: (x: T) => string) => {
  const m = new Map<string, { count: number; examples: T[] }>();
  for (const x of xs) {
    const k = key(x);
    const g = m.get(k) ?? { count: 0, examples: [] };
    g.count += 1;
    if (g.examples.length < EXAMPLES) g.examples.push(x);
    m.set(k, g);
  }
  return [...m.entries()].map(([kind, g]) => ({ kind, ...g })).sort((a, b) => b.count - a.count);
};

// A violation's kind: its directive and the blocked origin or scheme (paths and data payloads dropped).
const blockedKind = (b: string) => (/^https?:/.test(b) ? new URL(b).origin : b.slice(0, 20));
const reportKind = (r: unknown) => {
  const c = (r as { 'csp-report'?: Rec })?.['csp-report'] ?? {};
  return `${String(c['effective-directive'] ?? c['violated-directive'])} ${blockedKind(String(c['blocked-uri'] ?? ''))} ${String(c['disposition'] ?? '')}`;
};
const consoleKind = (m: string) => m.replace(/'data:[^']*'/g, "'data:…'").replace(/https?:\/\/[^\s'"]+/g, (u) => new URL(u).origin).slice(0, 140);

export const compactScenario = (s: Rec): Rec => {
  if (s.compacted === true) return s;
  const ev = (s.csp_enforced_events as { directive: string; blocked: string }[]) ?? [];
  const reports = (s.csp_reports_endpoint as unknown[]) ?? [];
  const cons = (s.console_csp as string[]) ?? [];
  const foreign = (s.foreign_requests as string[]) ?? [];
  const fonts = s.fonts as { urls?: string[]; not_ok?: string[] } & Rec;
  return {
    ...s,
    compacted: true,
    csp_enforced_events: { count: ev.length, by_kind: group(ev, (e) => `${e.directive} ${blockedKind(e.blocked)}`) },
    csp_reports_endpoint: { count: reports.length, by_kind: group(reports, reportKind) },
    console_csp: { count: cons.length, by_kind: group(cons, consoleKind).map(({ kind, count, examples }) => ({ kind, count, examples: examples.map((m) => m.slice(0, 300)) })) },
    foreign_requests: { count: foreign.length, by_origin: group(foreign, (u) => new URL(u).origin).map(({ kind, count, examples }) => ({ origin: kind, count, examples })) },
    fonts: {
      ...fonts,
      urls: { count: fonts.urls?.length ?? 0, same_origin: (fonts.urls ?? []).filter((u) => u.startsWith('/')) },
      not_ok: { count: fonts.not_ok?.length ?? 0, examples: (fonts.not_ok ?? []).slice(0, EXAMPLES) },
    },
  };
};

export const compact = (r: Rec): Rec => ({ ...r, scenarios: (r.scenarios as Rec[]).map(compactScenario) });

if (process.argv[1] === fileURLToPath(import.meta.url))
  for (const f of process.argv.slice(2)) writeFileSync(f, `${JSON.stringify(compact(JSON.parse(readFileSync(f, 'utf8')) as Rec), null, 2)}\n`);

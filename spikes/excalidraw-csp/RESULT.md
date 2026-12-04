# Spike: excalidraw-csp — RESULT

**Question** (README.md): under the app's exact CSP, does `@excalidraw/excalidraw` 0.18.1 render read-only and
editable scenes with zero CSP violations and zero requests to other origins? The conditions: fonts self-hosted; the
share, collaboration, library and AI UI hidden; `link`, `image` and `embeddable` elements refused. The question was
pre-registered in 9eea9c11 and revised after review round 1 in 347964c8. Both commits came before any browser run.

**Verdict: FAIL** on the pre-registered rule. The verdict run is run 3, in `results/2026-12-04T03-49-17-229Z/`. It
completed with no void step.

Failed clauses:

- **P1** in all 5 gated scenarios;
- **P2** in all 8 Excalidraw scenarios;
- **P3** in all 5 gated scenarios;
- **P5** in `edit-draw`.

P4 and P6 pass. No remedy was run.

**What FAIL means here.** Excalidraw 0.18.1 does not meet the zero-violation rule under the unchanged app CSP. It does
render, edit (drawing and labelling read back), export to PNG and load its self-hosted fonts. The CSP blocked every
attempt to reach another origin: no response came from esm.sh. The user-visible effect of the blocked icons and
cursors (F2, F3) was not measured.

Date: 2026-12-04. Command: `bash spikes/excalidraw-csp/run.sh`. Versions:

- Chromium 159.0.8154.6 (Playwright 1.65.1);
- Node v26.13.0;
- Excalidraw 0.18.1, React 19.3.1, Vite 8.3.8.

CSP sha256 `40acdb0e…ded54`. Cost $0: no model call, no `reader up`. `git diff --stat ff3e1c53 HEAD -- web` is empty:
nothing in `web/` changed.

## What fails, and why (measured)

| # | Finding | Scenarios | Clause |
| --- | --- | --- | --- |
| F1 | **The esm.sh font fallback.** Excalidraw constructs 232 `FontFace` objects. 230 of them carry two sources: `url(<EXCALIDRAW_ASSET_PATH>/fonts/…)` first, then `url(https://esm.sh/@excalidraw/excalidraw@0.18.1/dist/prod/fonts/…)` (`probes/fonts.mjs`). 209 of the 230 are Xiaolai (CJK) subsets (raw run-1 events). Chromium raises **one `font-src` violation per such face at load**, 230 in all. Their source is the lazy `Canvas-*.js` chunk. CDP shows 230 request attempts to esm.sh, with initiator `parser`. Each ends in `loadingFailed` with `blockedReason: csp`; the probe saw **0 responses** from esm.sh. The self-hosted fonts work. Excalifont loads from `/excalidraw-assets/fonts/`: 1 file for English, 2 with Cyrillic, status 200, `font/woff2`. No face is in `error`. The prediction "not requested while the self-hosted URL succeeds" was wrong. | every Excalidraw page | P1, P2, P3 |
| F2 | **Four `data:` images at load.** The package creates `<img>` elements with `data:image/svg+xml` sources at module load (`chunk-K2UTITRG.js`): an image placeholder icon, a 668-unit icon and two 16 px link icons. `img-src 'self' blob:` blocks all four. | every Excalidraw page | P1 |
| F3 | **Data-URL cursors.** Editing adds `img-src data:` violations for cursor images built from a canvas. One is a 20 × 20 PNG (the eraser). The other is a 16 × 16 PNG, also raised in `edit-completion-ru`, where only the arrow tool and text editing were used. The control proved that headless Chromium reports a data: cursor (`data_cursor_violation: true`). This was predicted. | `edit-draw` (+3), `edit-completion-ru` (+1) | P1 |
| F4 | **"Add to library"** appears in the context menu of a selected element, as an `li` and a `button`. The library sidebar trigger is hidden, but this entry is a second way into the library feature. | `edit-draw` | P5 |

Per scenario, run 3. "Enforced" counts violation events by kind; "Reports" are those received at the endpoint;
"Console" counts CSP console messages; the next column counts requests to other origins.

| Scenario | Gated | Enforced violations by kind | Reports | Console | Other-origin requests | Other checks |
| --- | --- | --- | --- | --- | --- | --- |
| `control` | proof | style-src-attr 1, img-src example.invalid 1, img-src data 1 | 4 (3 document, 1 worker) | 6 | 2 recorded: the `window.open` navigation, aborted by the route; the cross-origin `<img>`, blocked by CSP (it also raised an `img-src` event) | every capture path fired |
| `view-worked` | yes | font-src esm.sh 230, img-src data 4 | 96 | 468 | 230 (esm.sh) | 24/24 elements, ink 4,956 px, white corner |
| `view-max-ru` | yes | font-src esm.sh 230, img-src data 4 | 96 | 468 | 230 | 41/41, ink 25,746 |
| `edit-draw` | yes | font-src esm.sh 230, img-src data 7 | 98 | 474 | 230 | 10/10; drawn edge `sets → func` and "New node" read back; visible tools: lock, hand, selection, rectangle, diamond, ellipse, arrow, line, freedraw, text, eraser (no image, embeddable or magicframe) |
| `edit-completion-ru` | yes | font-src esm.sh 230, img-src data 5 | 96 | 470 | 230 | 12/12; "Осадки" and `rain → river` read back |
| `export-png` | yes | font-src esm.sh 230, img-src data 4 | 96 | 468 | 230 | PNG 26,460 B |
| `export-svg` | no | font-src 230, **style-src-attr 9**, img-src data 4, **script-src eval 1** | 98 | 488 | 230 | SVG 45,469 chars; console "Skipped glyph subsetting EvalError" (the export continues without subsetting) |
| `export-svg-nofonts` | no | font-src 230, **style-src-attr 9**, img-src data 4 | 96 | 486 | 230 | SVG 12,111 chars |
| `hostile-raw` | no | font-src 230, img-src data 6 | 97 | 472 | 230 | see below |

No WebSocket was opened in any scenario, and esm.sh was the only other origin requested.

How the three violation sources compare:

- The console holds twice the events, because the Report-Only twin logs each violation again.
- The endpoint is not a complete count. In raw run 1, the font reports are the first 95 distinct URLs, which looks
  like a cap near 95. The 4 `data:` events gave 1 report and 9 `style-src-attr` events gave 1, so reports are also
  deduplicated. Chromium's source was not checked.
- The document events are complete. P1 counts all three sources.

P2 cannot see a request attempted from a worker that is blocked by CSP. Such an attempt is visible only at the
endpoint. In the control, the worker's report did arrive.

**What passed.**

- **P4.** Every gated scene rendered:
  - element counts are equal;
  - the background is opaque white;
  - ink covers between 0.43 % and 2.23 % of the canvas;
  - drawing and labelling read back through `fromScene`;
  - PNG export works.
- **P5, apart from F4.** No egress control is visible in these states:
  - the initial state of every gated scenario;
  - in `edit-draw`, the colour popover, the main menu, the help dialog (its external links are hidden) and the canvas
    context menu.

  The command palette is not mounted in 0.18.1: Ctrl/Cmd+/ and Ctrl/Cmd+Shift+P opened no dialog.
- **P6.** The `diagram/v1` unit and property tests pass, 24/24.

**Element links (reported, not gated).** "Add link" (Cmd+K) appears in the selected element's properties panel and in
its context menu. "Copy link to object" appears in the context menu.

**`hostile-raw`: the CSP as the second line (reported).** All four hostile elements survive Excalidraw's `restore`:

| Element | Link after restore | What happened |
| --- | --- | --- |
| Rectangle | `https://example.invalid/phish` | kept |
| `embeddable` | the YouTube URL | no frame was created (`validateEmbeddable={false}`) |
| Image | `null` | its `data:` file was blocked by `img-src` (+2 events) |
| `iframe` | `null` | rendered as an `<iframe srcdoc>` holding the fixture's HTML (16 characters) |

The iframe's sandbox is `allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox allow-presentation
allow-downloads`. No `frame-src` violation was raised for it. The mechanism (srcdoc involves no fetch) is assumed,
not verified. So under this CSP, **`validateScene` is the only line against `iframe` elements**. It was not measured
whether a script inside the srcdoc would run under the inherited policy.

## Bundle growth (reported, not judged)

From the Vite manifest, gzip level 9:

| Part | Raw B | Gzip B |
| --- | --- | --- |
| Lazy chunk `src/Canvas.tsx` (Excalidraw + diagram/v1 + harness; one file) | 1,137,880 | **360,249** |
| Its CSS (Excalidraw `index.css` + harness.css) | 142,226 | **22,218** |
| Entry, for context (React, ReactDOM, the harness page) | 222,780 | 69,263 |
| Dynamic chunks the lazy chunk may load, not loaded unless used (83 chunks: locales, Mermaid, font subsetting, …) | 3,741,051 | 1,357,874 |

The research note's hypothesis was 0.35 to 0.45 MB of gzipped JS plus 145 KB of CSS. The JS falls inside that range.
The 145 KB of CSS was a raw size; gzipped, it is 22 KB.

Bytes transferred per page, uncompressed (the spike's server does not gzip):

- scripts: 1,367,315 B, or 1,397,454 B with the ru-RU locale chunk;
- stylesheet: 142,257 B;
- fonts: 85,940 B, or 99,249 B with Cyrillic.

`export-svg` also loads the subsetting chunks, 6,371,214 B of scripts in all, and fetches 24,969 B of font data.

## Observations for the WEB-DIAGRAM spec and the follow-up ADR (not part of the rule)

**Measured in this spike:**

- **The `diagram/v1` converter needed two fixes that only the browser showed.**
  - The skeleton API keeps the arrow points it is given. With centre-to-centre points, arrowheads and labels sat
    inside the boxes. Arrows now run from border to border, checked by a property test.
  - Excalidraw binds a drawn arrow to a transparent shape only near its outline. The node boxes are now filled white.
- **A label can overflow its box.** In `edit-draw`, "Graphs of functions" overflows its 200 px box on one line, while
  the 60-character Cyrillic label wraps. One unmeasured hypothesis: the text was measured before Excalifont loaded.
  The spec should measure or refresh text after the fonts load, or size boxes by their labels.
- **Zoom.** Converted diagrams open at 100 % zoom with `scrollToContent`. A 12-node layered diagram is taller than
  900 px.
- **Font serving.** In the app, Caddy's SPA `try_files` would answer a missing `/excalidraw-assets/fonts/*.woff2`
  with `index.html` and status 200. Serve the fonts under `/assets/`, or check the content type, as P3 does here.
- **Self-hosting cost.** Self-hosting means 234 woff2 files, 13 MB on disk. The three Assistant UI fonts arrive by a
  second path: Vite emits them from `index.css` under `/assets/`.
- **Console noise.** Each canvas mount logs about 468 CSP console lines under this CSP. Real signals drown in them,
  and an assertion that the console is clean cannot pass.

**Reported by the result reviewer's own local probe (not measured by this spike's harness; to re-check in the spec):**

- **The hidden Library trigger still takes keyboard focus.** Its checkbox stays in the tab order, as the 4th Tab
  stop. Space and Enter did not open the sidebar. Hiding the element is not disabling it: remove the control or make
  it `inert`, and test by keyboard.
- **Hidden tools still answer their shortcuts.** `f` creates a `frame`. `9` (image) opened no file chooser.
- **Cmd+K adds a link inside the session.** On a selected node it set a link to another origin and rendered a
  visible anchor. `validateScene` runs when a scene is stored, so it does not cover a click within the session.
- **View mode keeps its menus.** It still has the main menu, and `?` opens the help dialog. The view scenarios here
  scanned only the initial state.
- **The srcdoc iframe can navigate out without a script.** Its sandbox allows popups that escape it, forms and
  downloads. `validateScene` must also guard paste and import, which were not exercised.

## What it would take to pass

**Remedies: hypotheses, none was run.**

1. **F1.** Rewrite the package's `ASSETS_FALLBACK_URL` at build time to the self-hosted path (a Vite transform of the
   one string). Or pin a release that lets the integration drop the fallback. The `next` builds were not checked.
2. **F2 and F3.** These come from the package's own code. Removing them needs either a patched build, with the
   data-URL icons and cursors replaced by files, or `data:` added to `img-src`. Adding `data:` changes the app CSP
   and needs an ADR. For the cursors, a stylesheet rule `cursor: … !important` on the interactive canvas might stop
   the data-URL cursor from being used (untested).
3. **F4.** Hide "Add to library" with a stylesheet rule, or build a custom context menu. Whether 0.18.1 offers a
   context-menu hook was not checked.

**Recommendations from the measurements:**

4. Never call `exportToSvg`. It raises 9 `style-src-attr` violations, plus one `unsafe-eval` violation when fonts are
   inlined. PNG export is clean apart from F1 and F2.
5. Keep `validateScene` mandatory on every scene that is stored, served, pasted or imported. Under this CSP it is the
   only line against `iframe` (srcdoc) and the first line against links. In-session link creation needs its own
   guard: hide Cmd+K and the link UI, or neutralise element links on render.

**For the owner, in the proposed ADR** (docs/progress.yaml `V.adr-visual-diagrams`). The options:

- patch the package (1 to 3);
- add `data:` to `img-src`;
- accept and document the violations: no request leaves, but about 234 violations per mount;
- choose another canvas.

## Run log

| Run | Directory | Verdict | What went wrong | Fix |
| --- | --- | --- | --- | --- |
| 1 | `results/2026-12-04T03-41-19-202Z` | FAIL, with 2 void steps | (a) **A recorded P5 failure, later reclassified as a scan defect, not a void step.** The scan counted 12 hits in `edit-draw` and 2 in `edit-completion-ru`. Of these, 10 + 2 were false: "Library" and `.default-sidebar-trigger`, found visible through a 0 × 0 `label` around a `display:none` trigger. The other 2 in `edit-draw` were "Add to library", which is F4. (b) The help dialog ignored Escape while the canvas had focus, so the canvas context menu could not open; `edit-draw` threw. (c) The double-click on the blank node hit an arrow's label, because arrows ran centre to centre; the `edit-completion-ru` read-back failed | Harness: an element counts as visible only with a non-zero bounding box. The modal is closed on its backdrop, and the closing is checked. iframe attributes are recorded in `hostile-raw`. **Converter: arrows run border to border** |
| 2 | `results/2026-12-04T03-47-53-916Z` | FAIL, with 2 void steps | Drawn arrows stayed unbound (`unboundArrows: 1`). Excalidraw binds to a transparent shape only near its outline | **Converter: node boxes filled white** (`backgroundColor`, `fillStyle: solid`) |
| 3 | `results/2026-12-04T03-49-17-229Z` | **FAIL, complete** | none | — |

**Disclosures.**

- **The converter is part of the integration and changed between runs.** README's "Integration under test" includes
  the scene pipeline (`validate` → `toExcalidraw`), and the void rule forbids changing the integration to make a run
  non-void. The converter was changed twice, for exactly that reason (fix (c) of run 1 and the fix of run 2). These
  are deviations from the pre-registration. They cannot move the verdict, for two reasons. Run 1 was already FAIL by
  the rule before any change. And the counts behind F1 to F3 in `edit-draw` were the same before and after the
  changes: 230 font-src, 4 data: images at load, +3 cursors. `src/Canvas.tsx`, `src/harness.css`, `src/main.tsx`,
  `fixtures/`, `control/` and `vite.config.ts` were not changed after 347964c8.
- **`run.mts` changed after run 3.** The `compact` import and the line that writes `result.json` were edited, so the
  committed harness is not byte-identical to the one that produced the verdict run. The measures and the rule were
  not changed.
- **Local commits were rewritten before any push.** Runs 1 and 2 were first committed with their raw `result.json`
  files, 3.7 MB each. Those two local, unpushed commits were reset and recommitted with compacted results (934050d4).
  Run 3's raw file was never committed. The result reviewer compared the raw run-1 and run-2 files, taken from the
  reflog, with the compacted ones. Verdict, failures, voids, bundle, every count, the counts by kind, the checks and
  the egress and link lists are identical.
- **`compact.mts` was applied after run 3** to all three `result.json` files. Lists became counts by kind, with 3
  examples each. The counts are unchanged.
- **Debug probes between runs** ran from a scratch directory and are not measurements. The probe that backs F1 is
  committed as `probes/fonts.mjs`. It runs **without the abort route**, on the live network, and relies on the CSP
  alone to keep requests local. Its output in this session: 232 faces constructed; 230 with the self URL first and
  esm.sh second; 230 esm.sh `loadingFailed` with `blockedReason: csp`; 0 esm.sh responses.
- `__harness.elements()`, a read-only debug accessor, was added to `Canvas.tsx` after review round 1, before run 1.

## Limits

- Chromium only.
- Plain HTTP on `localhost` with the same headers, not Caddy's HTTPS.
- The harness page, not the app shell.
- Only the interactions listed in README.md.
- F1's mechanism, CSP checks at `FontFace` construction, is what CDP shows. It is not explained from Chromium's source.

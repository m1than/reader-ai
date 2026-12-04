# Spike: excalidraw-csp — RESULT

**Question** (README, pre-registered in 9eea9c11, revised after review round 1 in 347964c8, both before any browser
run): under the app's exact CSP, does `@excalidraw/excalidraw` 0.18.1 render read-only and editable scenes with zero
CSP violations and zero requests to other origins, fonts self-hosted, share/collaboration/library/AI UI hidden, and
`link`/`image`/`embeddable` refused?

**Verdict: FAIL** (run 3, `results/2026-12-04T03-49-17-229Z/`, complete, no void step). Failed clauses: **P1** in all
5 gated scenarios, **P2** in all 8 Excalidraw scenarios, **P3** in all 5 gated scenarios, **P5** in `edit-draw`.
P4 and P6 pass. The integration under test was not changed between runs; no remedy was run.

Date: 2026-12-04. `bash spikes/excalidraw-csp/run.sh`. Chromium 159.0.8154.6 (Playwright 1.65.1), Node v26.13.0,
Excalidraw 0.18.1, React 19.3.1, Vite 8.3.8. CSP sha256 `40acdb0e…ded54`. $0: no model call, no `reader up`.
`git diff --stat ff3e1c53 HEAD -- web` is empty: nothing in `web/` changed.

## What fails, and why (measured)

| # | Finding | Scenarios | Clause |
| --- | --- | --- | --- |
| F1 | **The esm.sh font fallback.** Excalidraw builds each of its 232 `FontFace` objects with `src: url(<EXCALIDRAW_ASSET_PATH>/fonts/…), url(https://esm.sh/@excalidraw/excalidraw@0.18.1/dist/prod/fonts/…)` (self first; `probes/fonts.mjs`). Chromium raises **230 `font-src` violations at load** (source: the lazy `Canvas-*.js` chunk), one per face, and issues 230 request attempts to `esm.sh` (CDP initiator `parser`); every one ends in `loadingFailed` with `blockedReason: csp` and there is **no response** from esm.sh. The self-hosted fonts do work: Excalifont loads from `/excalidraw-assets/fonts/` (1 file for English, 2 with Cyrillic), status 200, `font/woff2`, no face in `error`. The prediction "not requested while the self-hosted URL succeeds" was wrong. | every Excalidraw page | P1, P2, P3 |
| F2 | **Four `data:` images at load.** The package creates `<img>` elements with `data:image/svg+xml` sources at module load (an image placeholder icon, a 668-unit icon and two 16 px link icons, `chunk-K2UTITRG.js`); `img-src 'self' blob:` blocks all four. | every Excalidraw page | P1 |
| F3 | **Data-URL cursors.** Editing adds `img-src data:` violations for cursor images built from a canvas: a 20 × 20 PNG (the eraser) and a 16 × 16 PNG (also raised in `edit-completion-ru`, where only the arrow tool and text editing were used). The control proved headless Chromium reports a data: cursor (`data_cursor_violation: true`). Predicted. | `edit-draw` (+3), `edit-completion-ru` (+1) | P1 |
| F4 | **"Add to library"** is in the context menu of a selected element (`li` and `button`). The library sidebar trigger itself is hidden; this entry is a second door into the library feature. | `edit-draw` | P5 |

Per scenario, run 3 (enforced events / endpoint reports / console messages; requests to other origins):

| Scenario | Gated | Enforced violations by kind | Reports | Console | Other-origin requests | Other checks |
| --- | --- | --- | --- | --- | --- | --- |
| `control` | proof | style-src-attr 1, img-src example.invalid 1, img-src data 1 | 4 (3 document, 1 worker) | 6 | 2 aborted (window.open, img) | all capture paths fired |
| `view-worked` | yes | font-src esm.sh 230, img-src data 4 | 96 | 468 | 230 (esm.sh) | 24/24 elements, ink 4,956 px, white corner |
| `view-max-ru` | yes | font-src esm.sh 230, img-src data 4 | 96 | 468 | 230 | 41/41, ink 25,746 |
| `edit-draw` | yes | font-src esm.sh 230, img-src data 7 | 98 | 474 | 230 | 10/10; drawn edge `sets → func` and "New node" read back; tools: lock, hand, selection, rectangle, diamond, ellipse, arrow, line, freedraw, text, eraser (no image, embeddable, magicframe) |
| `edit-completion-ru` | yes | font-src esm.sh 230, img-src data 5 | 96 | 470 | 230 | 12/12; "Осадки" and `rain → river` read back |
| `export-png` | yes | font-src esm.sh 230, img-src data 4 | 96 | 468 | 230 | PNG 26,460 B |
| `export-svg` | no | font-src 230, **style-src-attr 9**, img-src data 4, **script-src eval 1** | 98 | 488 | 230 | SVG 45,469 chars; console "Skipped glyph subsetting EvalError" (the export continues without subsetting) |
| `export-svg-nofonts` | no | font-src 230, **style-src-attr 9**, img-src data 4 | 96 | 486 | 230 | SVG 12,111 chars |
| `hostile-raw` | no | font-src 230, img-src data 6 | 97 | 472 | 230 | see below |

No WebSocket was opened in any scenario. The only other origin requested was esm.sh. Console counts are twice the
events because the Report-Only twin logs each violation again. The endpoint received about 96 reports per page
against 234 events. Chromium seems to cap `report-uri` reports per document. This is an observation; Chromium's
source was not checked. The document events are complete, and P1 counts all three sources.

**What passed.** P4: every gated scene rendered (element counts equal, opaque white background, ink between 0.4 % and
2.2 % of the canvas), drawing and labelling read back through `fromScene`, PNG export works. P5 apart from F4: no
egress control is visible in the initial state of any gated scenario, in the colour popover, the main menu, the help
dialog (its external links are hidden) or the canvas context menu; the command palette is not mounted in 0.18.1
(Ctrl/Cmd+/ and Ctrl/Cmd+Shift+P opened no dialog). P6: `diagram/v1` unit and property tests 24/24.

**Element links (reported, not gated).** "Add link" (Cmd+K) appears in the selected element's properties panel and in its context
menu, and "Copy link to object" appears in the context menu. A learner can put a link on an element, so refusing links
depends on `validateScene` when a scene is stored or served.

**`hostile-raw` (reported; the CSP as the second line).** All four hostile elements survive Excalidraw's `restore`
with their links: the rectangle with `https://example.invalid/phish`, the image, the YouTube `embeddable` and the
`iframe`. The embeddable creates no frame (`validateEmbeddable={false}`). The image's `data:` file is blocked by
`img-src` (+2 events). **The `iframe` element is rendered as an `<iframe srcdoc>`** holding the fixture's HTML
(16 characters). Its sandbox is `allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox
allow-presentation allow-downloads`. `frame-src 'none'` did not stop it and raised no violation, because srcdoc is
not a fetch. So **the CSP is not a second line for `iframe` elements**; only `validateScene` refuses them. Whether a
script inside the srcdoc would run under the inherited policy was not measured.

## Bundle growth (reported, not judged)

From the Vite manifest, gzip level 9:

| Part | Raw B | Gzip B |
| --- | --- | --- |
| Lazy chunk `src/Canvas.tsx` (Excalidraw + diagram/v1 + harness; one file) | 1,137,880 | **360,249** |
| Its CSS (Excalidraw `index.css` + harness.css) | 142,226 | **22,218** |
| Entry for context (React, ReactDOM, the harness page) | 222,780 | 69,263 |
| Dynamic chunks the lazy chunk may load, not loaded unless used (83: locales, Mermaid, font subsetting, …) | 3,741,051 | 1,357,874 |

The research note's hypothesis was 0.35 to 0.45 MB of gzipped JS plus 145 KB of CSS. The JS is inside that range.
The 145 KB of CSS is the raw size; gzipped it is 22 KB. Transferred per page, uncompressed because the spike's server
does not gzip: scripts 1,367,315 B (1,397,454 B with the ru-RU locale chunk), stylesheet 142,257 B, fonts 85,940 B
(99,249 B with Cyrillic). `export-svg` also loads the subsetting chunks (6,371,214 B of scripts in all) and fetches
24,969 B of font data.

## Observations for the WEB-DIAGRAM spec (not part of the rule)

- **The converter (`diagram/v1`) needed two fixes that only the browser showed.** Arrows from the skeleton API keep
  the given points. Centre-to-centre points put arrowheads and labels inside the boxes, so they now run border to
  border, with a property test. A drawn arrow binds only near the outline of a transparent shape, so the node boxes
  are now filled white.
- The label "Graphs of functions" overflows its 200 px box on one line in `edit-draw`, while the 60-character
  Cyrillic label wraps. A hypothesis, unmeasured: text measured before Excalifont loaded. The spec should measure or
  refresh text after fonts load, or size boxes by label.
- Converted diagrams open at 100 % zoom with `scrollToContent`. A 12-node layered diagram is taller than 900 px.
- Fonts in the app: Caddy's SPA `try_files` would answer a missing `/excalidraw-assets/fonts/*.woff2` with
  `index.html` (200). Serve them under `/assets/` or check the content type, as P3 did here.

## What it would take to pass (hypotheses: no remedy was run)

1. F1: rewrite the package's `ASSETS_FALLBACK_URL` at build time (a Vite transform of the one string) to the
   self-hosted path, or pin a release that lets the integration drop the fallback. The `next` builds were not checked.
2. F2 and F3: these come from the package's own code. Removing them needs either a patched build (data-URL icons
   and cursors replaced by files) or `data:` in `img-src`. The second is a change to the app CSP and needs an ADR.
   For cursors, a stylesheet `cursor: … !important` on the interactive canvas might stop the data-URL cursor from
   being used. This is untested.
3. F4: hide "Add to library" with a stylesheet rule, or build a custom context menu. Whether 0.18.1 offers a
   context-menu hook was not checked.
4. Never call `exportToSvg` (9 `style-src-attr`, plus `unsafe-eval` with fonts inlined); PNG export is clean apart
   from F1 and F2.
5. Keep `validateScene` mandatory on every stored or served scene. Under this CSP it is the only line against `iframe`
   (srcdoc), and the first line against links.

Without (1) to (3), Excalidraw 0.18.1 does not run under the unchanged app CSP. The choice between patching the
package, changing `img-src`, and another canvas belongs to the owner. It goes into the proposed ADR
(docs/progress.yaml `V.adr-visual-diagrams`).

## Run log

| Run | Directory | Verdict | Void steps and cause | Fix (harness or converter only; integration unchanged) |
| --- | --- | --- | --- | --- |
| 1 | `results/2026-12-04T03-41-19-202Z` | FAIL, 2 void | (a) The egress scan counted a zero-width inline `label` around the `display:none` sidebar trigger as visible: false P5 hits "Library" and `.default-sidebar-trigger`, initial state and every later state. (b) The help dialog ignored Escape while the canvas had focus, so the canvas context menu could not open (`edit-draw` threw). (c) The double-click on the blank node hit an arrow's label, because arrows ran centre to centre (`edit-completion-ru` read-back) | Visibility needs a non-zero bounding box. The modal is closed on its backdrop and its closing is checked. Arrows run border to border. iframe attributes are recorded in `hostile-raw` |
| 2 | `results/2026-12-04T03-47-53-916Z` | FAIL, 2 void | Drawn arrows stayed unbound (`unboundArrows: 1`): Excalidraw binds to a transparent shape only near its outline | Node boxes filled white (`backgroundColor`, `fillStyle: solid`) |
| 3 | `results/2026-12-04T03-49-17-229Z` | **FAIL, complete** | none | — |

F1 and F2 were identical in all three runs (230 esm.sh font-src, 4 data: images at load). The fixes did not touch
them. After review round 1 and before run 1, `__harness.elements()` (a read-only debug accessor) was added to
`Canvas.tsx`. After run 3, `compact.mts` was applied to all three `result.json` files: lists became counts by kind
with 3 examples each, and the counts are unchanged. Debug probes between runs were run from a scratch directory and
are not measurements. The one that backs F1 is committed as `probes/fonts.mjs`; its output in this session was 232
faces constructed, 230 self-first with esm.sh second, 230 esm.sh `loadingFailed` with `blockedReason: csp`, and
0 esm.sh responses.

## Limits

Chromium only. Plain HTTP on `localhost` with the same headers, not Caddy's HTTPS. The harness page, not the app
shell. Only the interactions listed in README.md. The interpretation of F1 (CSP checks at `FontFace` construction)
is what CDP shows; it is not explained from Chromium's source.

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

---

## Patched build (2026-12-04)

**Question** (README.md "Patched build", pre-registered in 626868b3, revised after review round 1 in 63ebd2cf, both
before any build or run of the patched configuration): with the build-time patch set applied, does the same harness
under the same CSP meet P1 to P6 unchanged, plus P7 (reproducible, fails closed) and P8 (no regression)?

**Verdict: PASS** on the pre-registered rule. The verdict run is patched run 1, in
`results/2026-12-04T04-19-09-438Z/`: complete, no void, no failure, on the first run. The run-3 verdict above (FAIL,
unpatched) stands; this is a new configuration, not a re-roll.

**What PASS means here.** In the **production build** with the patch, Excalidraw 0.18.1 renders, edits and exports
PNG under the unchanged app CSP with 0 violations and 0 requests to another origin, in the scenarios and states this
harness exercises. It does not mean: clean in `vite dev`, Storybook dev or Vitest (the plugin is build-only); clean
on paths the harness does not exercise (paste, drag-and-drop, import, the laser and image tools by shortcut, the
library sidebar by keyboard); or safe against hostile scenes without `validateScene` (below).

Commands: `bash spikes/excalidraw-csp/run.sh`. Versions as run 3: Chromium 159.0.8154.6 (Playwright 1.65.1), Node
v26.13.0, Excalidraw 0.18.1, React 19.3.1, Vite 8.3.8. CSP sha256 `40acdb0e…ded54`, equal to run 3 (`run.mts`
checks it). Cost $0: no model call, no `reader up`. `git diff --stat 176f8f50 HEAD -- web` (this branch's base,
V/wave3) is empty: nothing in `web/` changed. (`ff3e1c53..HEAD` is not empty any more: V/wave3 merged other web
work since run 3.)

### The patch (`patch/excalidraw-patch.ts`)

Nine rows, declared as data, applied by a Vite plugin in the `load` hook (`enforce: 'pre'`, `apply: 'build'`) to
three files of the package's `dist/prod/`. The plugin's manifest (`dist/.vite/excalidraw-patch.json`, copied into
`result.json`) shows every row applied with its expected count: `font-fallback-push` 1, `font-fallback-const` 1,
`module-img-data` 4, `eraser-cursor` 1, `laser-cursor` 1, `image-preview-cursor` 1, `css-data-urls` 7,
`context-menu-library` 1, `context-menu-copy-svg` 1 + 1. The three files matched their pinned sha256. Seven assets
were emitted from the package's own bytes into `assets/excalidraw-patch/`: 6 SVGs and 1 PNG (the five identical
checkerboard PNGs dedupe to one), 3,027 B in all. Vite warns that the three CSS asset URLs "didn't resolve at build
time"; as pre-registered, it leaves them as written.

### Results

| Clause | Result |
| --- | --- |
| P1 | 0 enforced events, 0 endpoint reports, 0 CSP console messages in all 5 gated scenarios (run 3: 234 to 237 events, 96 to 98 reports, 468 to 474 console lines each) |
| P2 | 0 requests or WebSockets to another origin in all 8 Excalidraw scenarios (run 3: 230 each, all to esm.sh) |
| P3 | 4 font requests per English page, 5 with Cyrillic, all same-origin, 200, `font/woff2`, no face in `error`. The 4 are 3 Assistant UI fonts (`/assets/`) and Excalifont (`/excalidraw-assets/fonts/`); same bytes as run 3 (85,940 B; 99,249 B with Cyrillic) |
| P4 / P8(a) | element counts equal (24/24, 41/41, 10/10, 12/12, 24/24); opaque white corner; ink 4,956 to 25,747 px of 1,152,000; PNG export 26,223 B |
| P5 | no visible egress control in any state; no image, embeddable or magicframe tool |
| P6 | `diagram/v1` unit and property tests pass (24) |
| P7(a) | manifest complete, version 0.18.1, pinned sha256 |
| P7(b) | patch tests pass (9): clean apply; throws on another sha256, on an altered anchor of every row, on a missing target or unapplied row, on a `?query` id, a `dist/dev/` id, a second package root, a `\0` id and a double load; CSS check catches all three quote forms and upper case; decoded SVGs start with `<svg`, the PNG with its signature. `run.sh` ran 33 unit tests in all |
| P7(c) | `dist/assets/` (159 JS and CSS files): 0 `esm.sh`, 0 CSS `data:` URLs. The code scans `dist/assets/` at top level, not all of `dist/` as README says; every JS and CSS file of this build is there (the result reviewer's `find dist` count is also 159) |
| P8(b) | read-backs met: `edit-draw` edge `sets → func` and "New node"; `edit-completion-ru` node `rain` "Осадки" and edge `rain → river` |
| P8(c), (d) | no thrown step; 0 page errors in every scenario |
| P8(e) | every `assets/excalidraw-patch/*` request same-origin, 200, `image/svg+xml` or `image/png` |
| P8(f) | selection context menu: Cut, Copy, Paste, Wrap selection in frame, Copy to clipboard as PNG, Copy styles, Paste styles, Send backward, Bring forward, Send to back, Bring to front, Flip horizontal, Flip vertical, Edit arrow, Add link, Copy link to object, Duplicate, Lock, Delete. Canvas context menu: Paste, Copy to clipboard as PNG, Select all, Toggle grid, Snap to objects, Zen mode, Canvas & Shape properties. Neither "Add to library" nor "Copy to clipboard as SVG" |

**Fail closed, end to end (not part of the rule; added evidence for P7).** Besides the unit tests, four full
`vite build` runs used a scratch config (not committed) that imports the real plugin and the real spike root, with
one tamper each: none → exit 0; a row's anchor changed → exit 1, "font-fallback-push expected 1 match(es) …, found 0";
`index.js` pin changed → exit 1, "sha256 … is not the pinned …"; `resolve.conditions` set to `development` (so
`dist/dev/` is bundled) → exit 1, "rows not applied: …" (all nine). The scratch config is not committed, so these
four builds are described, not reproducible from the repository. The `development` build stopped at the row check
first, so step 4's module-graph walk has fired only in the unit tests. The result reviewer checked that the walk is
not vacuous under Vite 8 / Rolldown: `getModuleIds()` returned 1,770 ids, 66 of them under
`@excalidraw/excalidraw/dist/`, all in `dist/prod/`, none with a query or `\0`.

**Reported, not gated.**

- Eraser: `freedraw_after_erase` 0. The eraser still erases with the CSS `crosshair` cursor.
- Emitted assets load as images (`naturalWidth`): checkerboard PNG 16, dropdown SVGs 292 and 292, the image
  placeholder and the 668-unit icon 150 each (no intrinsic size; the default), link icons 16 and 16. The 668-unit
  icon's inline `style` attribute raised no violation.
- `export-svg` (the integration never calls it): 9 `style-src-attr` and 1 `script-src` eval, as predicted; no
  `font-src`. `export-svg-nofonts`: 9 `style-src-attr`. Both now have 0 other-origin requests.
- `hostile-raw`: 2 `img-src data` events (the image element's `data:` file), as predicted. All four hostile elements
  survive restore as in run 3: the link `https://example.invalid/phish` is kept, the YouTube `embeddable` gets no
  frame, the image is blocked, and the `iframe` renders as a `srcdoc` iframe with the same sandbox
  (`allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox allow-presentation allow-downloads`).
  **The patch does nothing against hostile elements. `validateScene` stays the line against `link`, `image`,
  `embeddable` and `iframe` elements and `files`**; P6 proves the function only, and calling it on every stored,
  served, pasted and imported scene, plus an in-session link guard (Cmd+K, "Add link"), is the integration's job.
- Element links: "Add link" and "Copy link to object" are still in the selection context menu and the properties
  panel, as in run 3.

**Predictions vs results.**

- Right: F1 to F4 gone; `export-svg*` and `hostile-raw` counts.
- Wrong as written: "1 to 2 font requests per page". Measured 4 (5 with Cyrillic): 1 to 2 Excalifont files, plus the
  3 Assistant UI fonts the prediction forgot (they loaded in run 3 too).
- Not checkable: "the checkerboard PNG and dropdown SVGs are requested only when the swatches or a `<select>`
  render". The pre-registered `naturalWidth` probe requests every emitted asset in every scenario, so the request
  lists cannot tell the app's own requests from the probe's.
- Wrong: "the lazy chunk changes by less than 1 KB gzipped". It shrank by 1.5 KB (below), because the patch
  removes the inline SVG and PNG literals.

### Bundle (patched, gzip level 9)

| Part | Raw B | Gzip B | vs run 3 (gzip) |
| --- | --- | --- | --- |
| Lazy chunk `src/Canvas.tsx` | 1,133,949 | **358,747** | −1,502 |
| Its CSS | 141,150 | **21,724** | −494 |
| Emitted patch assets (7 files) | 3,027 | not measured | +3,027 raw, loaded as 7 requests |
| Entry, for context | 222,780 | 69,266 | +3 |
| Dynamic chunks, not loaded unless used (83) | 3,741,051 | 1,358,000 | +126 |

Bytes transferred per page, uncompressed: scripts 1,363,384 B (1,393,523 B with the ru-RU locale), stylesheet
141,181 B, images 3,108 B, fonts as P3. These include HTTP chunked framing (the spike server sends no
`content-length`): the 81 B between 3,108 and the 3,027 B emitted are the framing of 7 responses.

### What this means for the integration (V.adr-visual-diagrams, WEB-DIAGRAM)

- **The integration path.** The production build of the app applies this plugin (or the same table) to the pinned
  0.18.1, with the same fail-closed checks; an upgrade of Excalidraw is a new table and a re-run of this harness.
- Storybook's build needs the plugin as well; `vite dev` and Vitest stay unpatched and will log the run-3
  violations (WEB-UI's CSP assertions must run against the built app).
- In the app, the patch assets are emitted under `/assets/excalidraw-patch/`, next to Vite's other assets; the
  Excalidraw fonts still need a path that answers a miss with 404, not the SPA's `index.html` (above, "Font
  serving"). Neither was measured behind Caddy.
- Still open, not closed by the patch: `validateScene` on store, serve, paste and import; the in-session link
  guard; the hidden library trigger's keyboard focus; hidden tools' shortcuts (`f` creates a frame). These belong to
  the WEB-DIAGRAM spec.
- **Build-time evidence only** for three patched paths that no scenario executes: `laser-cursor`,
  `image-preview-cursor`, and the eraser function's second caller (a theme change with the eraser active). The
  anchors and the unit tests show the code is replaced; no browser run shows the result.
- For the integration's copy of the plugin (result review, not fixed in the spike, whose code is frozen after the
  verdict run): P8(f) cannot fail on an empty label list, so require both context menus to be non-empty and to hold
  a known item such as "Paste"; check the manifest against the imported `ROWS` and `PINNED` instead of a hand-copied
  id list; scan the build output recursively; reset the plugin's load counter per build, since
  `vite build --watch` would throw "loaded 2 time(s)" on a rebuild (it fails closed).

### Run log (patched build)

| Run | Directory | Verdict | What went wrong | Fix |
| --- | --- | --- | --- | --- |
| patched 1 | `results/2026-12-04T04-19-09-438Z` | **PASS, complete** | none | — |

Disclosures:

- Before the verdict run, the patched build was built once by hand (`vite build`, to check that the plugin runs
  under Vite 8 / Rolldown and that every row applies), and the patch tests ran. No browser run happened before the
  verdict run. The implementation (fb7beff4) was committed before the run; nothing in `patch/`, `run.mts`,
  `vite.config.ts` or the integration changed after it.
- Two test-only fixes before the commit: the patch test file first declared the Node environment, which skipped the
  jsdom setup file the shared config loads (it now runs under jsdom, which has Node's `Buffer` and `fs`); and one
  assertion matched the minifier's unrelated `vc` identifiers (it now checks the two context-menu anchors).
- The fail-closed tamper builds wrote to the scratch directory, not to `dist/`, and ran after the verdict run.
- `tsconfig.json` also gained `"patch"` in `include`, so the typecheck covers the patch module. README's "Harness
  changes (the only ones)" does not list it; it affects the typecheck only.

**Review.** deep-reviewer on the implementation and this write-up (fb7beff4 … f53df15f): **VERDICT approve**, no
blocking finding. Its non-blocking items are applied above as wording (font prediction re-scored, P7(c) scan scope,
tamper builds not reproducible and the walk unit-tested only, chunked framing, build-time-only rows, `tsconfig`)
or carried to the integration (P8(f) non-empty lists, manifest against `ROWS`, recursive scan, watch-mode reset).
It confirmed the rows, the fail-closed steps, the rule code, a byte-identical rebuild, sampled numbers against both
`result.json` files, and the `validateScene` statement. `node tools/trace/check.mjs` could not run in this worktree
(`Cannot find package 'yaml'`: no root `node_modules`).

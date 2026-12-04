# Spike: excalidraw-csp (pre-registration)

**Task** (docs/progress.yaml `V.spike.excalidraw-csp`): step 1 and the pure part of step 2 of slice S1 in
[docs/research/visual-learning-excalidraw-2026-12.md](../../docs/research/visual-learning-excalidraw-2026-12.md)
section 7.1. $0: no model call, no `reader up`, no secret, nothing in `web/` changed. npm packages are installed in
this directory only; `npx playwright install chromium` uses the user's Playwright cache
(`~/Library/Caches/ms-playwright`, which already holds the build `web/` uses). Spike code: never imported by shipped
code.

Deferred from note 7.1's step 1, by design: the Storybook story (a plain Vite page stands in: it loads the component
the same way, lazily, without Storybook's own scripts and styles in the measurement) and "WEB-UI INV-UI-4 still green"
(nothing in `web/` changes here; the integration's own INV-UI-4 run belongs to the WEB-DIAGRAM spec).

## Question

Under the app's **exact** CSP, does `@excalidraw/excalidraw` **0.18.1** render read-only and editable scenes with
**zero CSP violations** and **zero requests to other origins**, with fonts served by the app itself, the share,
collaboration, library and AI entry points hidden, and `link`, `image` and `embeddable` elements refused? Reported as
a number, not judged: the bundle growth (gzipped JS and CSS of the lazily loaded chunk).

## The CSP

`run.mts` reads it from `deploy/Caddyfile`, site `localhost` (the first site block), at run time and records it with
its sha256 in `result.json`. On this branch it is:

```
default-src 'self'; img-src 'self' blob:; connect-src 'self' wss://localhost; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'
```

`e2e/live/stage-1.sh` asserts the live header starts with `default-src 'self';` and ends with `frame-ancestors 'none'`.
No `'unsafe-inline'`, no `'unsafe-eval'`, no `data:` anywhere, no frames; `font-src`, `style-src`, `script-src` and
`worker-src` fall back to `default-src 'self'`.

## Setup

| Item | Value |
| --- | --- |
| Packages | pinned exactly in `package.json` (Excalidraw 0.18.1; React 19.3.1, Vite 8.3.8, Vitest 5.1.1, TypeScript 7.0.2, Playwright 1.65.1: the versions in `web/`) |
| Build | `vite build` of `index.html` → `src/main.tsx`, which sets `window.EXCALIDRAW_ASSET_PATH = '/excalidraw-assets/'` and `React.lazy`-loads `src/Canvas.tsx` (as a lesson route would). `assetsInlineLimit: 0` as in `web/vite.config.ts` |
| Server | `run.mts`: Node `http` on `127.0.0.1`, pages opened as `http://localhost:<port>` (so `'self'` is that origin). Every response carries the CSP above (enforced), the same policy as `Content-Security-Policy-Report-Only` plus `report-uri /__csp-report` (so violations in workers, which no document event sees, still reach the endpoint), `nosniff` and `no-referrer`. `dist/` is the app; `control/` the positive control; `/excalidraw-assets/fonts/*` is the package's own `dist/prod/fonts` (404 when missing) |
| Browser | Chromium (Playwright's build), headless, 1280 × 900, a fresh context per scenario. A context route aborts and counts every request to another origin, so nothing leaves the machine; WebSockets are recorded too |

### Integration under test (fixed now; `src/Canvas.tsx`, `src/harness.css`)

- Worked diagrams: `viewModeEnabled`. Draw and completion diagrams: edit mode. Scenes come from `diagram/v1` fixtures
  through `validate` → `toExcalidraw` (`convertToExcalidrawElements`, `regenerateIds: false`).
- `UIOptions.canvasActions`: `export`, `loadScene`, `saveToActiveFile`, `saveAsImage`, `changeViewBackgroundColor`,
  `toggleTheme` off; `clearCanvas` on. `UIOptions.tools.image: false`. `aiEnabled={false}`,
  `validateEmbeddable={false}`, no `renderTopRightUI` (no collaboration or share trigger), no `isCollaborating`.
- Our own `<MainMenu>` with only Clear canvas (no socials, no export, no collaboration item); our own `<WelcomeScreen>`
  with the toolbar hint only.
- `harness.css` (an app stylesheet) hides what props cannot turn off: the "more tools" trigger (web embed, frame,
  laser, Mermaid, AI), the library sidebar trigger (libraries.excalidraw.com) and the help dialog's header of external
  links.

This configuration is frozen for the verdict. A change to it after the first non-void run is a **remedy**: it may be
run and reported in RESULT.md, labelled "remedy, not pre-registered", and never changes the verdict.

## Scenarios

Gated scenarios count toward the pass rule; reported ones give numbers only (P2 covers every scenario).

| Scenario | Gated | Scene | What the harness does |
| --- | --- | --- | --- |
| `control` | proof | `control/` (no Excalidraw) | a `setAttribute('style')`; an element with a `url(data:…)` cursor set through CSSOM, hovered; an `<img>` from another origin; a same-origin module worker that `fetch`es another origin; a click that `window.open`s another origin |
| `view-worked` | yes | `worked-en` (7 nodes, 8 edges, flow-lr), view mode | load, fonts ready, scroll, Ctrl+wheel zoom |
| `view-max-ru` | yes | `max-ru` (12 nodes, 16 edges, layers, Cyrillic), view mode, `langCode` ru-RU (a lazy locale chunk) | load, scroll |
| `edit-draw` | yes | `draw-en` (5 nodes, edges hidden), edit mode | an arrow from Sets to Functions; a new rectangle labelled "New node"; a click on every visible toolbar tool with the pointer over the canvas; a free-draw stroke; the eraser over it; a free text; undo, redo; a selected node's stroke-colour popover and context menu; the main menu; the help dialog (`?`); the canvas context menu; Ctrl/Cmd+/ and Ctrl/Cmd+Shift+P (the command palette is not mounted in 0.18.1: whether a dialog opens is recorded) |
| `edit-completion-ru` | yes | `completion-ru` (cycle, one blanked node, one blanked edge), edit mode, ru-RU | type "Осадки" into the blank node; draw the missing edge |
| `export-png` | yes | `worked-en`, view mode | `exportToBlob({mimeType: 'image/png'})` |
| `export-svg` | no | as above | `exportToSvg` with fonts inlined (subsetting worker) |
| `export-svg-nofonts` | no | as above | `exportToSvg({skipInliningFonts: true})` |
| `hostile-raw` | no | `fixtures/hostile-scene.json` loaded **raw** (validator bypassed): an element link, an image with a `data:` file, a YouTube embeddable, an iframe | load; which elements survived Excalidraw's restore, iframes and images in the DOM, hover over the linked element (not clicked); observes the CSP as the second line |

All fixtures are synthetic (`fixtures/`), no book text.

## Measures

Per scenario: CSP violations from three sources — `securitypolicyviolation` events with disposition `enforce` in
every frame of every page of the context (the main frame must answer, else the run stops); reports received by
`/__csp-report` (attributed by the report's `document-uri`, which carries `?scenario=` or `/control/`; a report with
neither, as from an app worker, by the scenario's time window); console messages of the page and its workers matching
`Content Security Policy|Refused to`. Every request URL and origin (data: and blob: excluded; they reach no origin)
and every WebSocket URL; font requests (resource type `font`) with status, content type and bytes;
`document.fonts` faces loaded and failed; elements in the scene vs expected; the static canvas: an opaque white
pixel at (5, 5) and the count of opaque (alpha ≥ 128) pixels with a channel below 200; the scene read back with
`fromScene`.

**Egress controls**, in each UI state reached: visible anchors whose href is another origin; visible buttons, menu
items, options, labels and list items whose combined `innerText`, `aria-label` and `title` match
`collaborat|share|librar|excalidraw\+|sign ?up|text to diagram|mermaid|web embed|embed|wireframe|generate|export|save to|github|discord|twitter|blog|documentation|youtube`
or the package's ru-RU strings for the same (`взаимодейств|библиотек|в диаграмм|экспорт|сохранить как|документац|блог|поделит|встраив|сгенерир|отправьте`);
and, independent of language, any visible element matching `.default-sidebar-trigger`,
`.App-toolbar__extra-tools-trigger`, `.HelpDialog__header`, `.collab-button`, `.ttd-dialog`,
`[data-testid="json-export-button"]`, `[data-testid="toolbar-image|embeddable|magicframe"]`,
`.library-menu-browse-button`, `.layer-ui__library`. **Element-link controls** (text `\blink\b|ссылк`) are recorded
per state and reported, not gated.

Bundle (reported): from the Vite manifest, the lazy chunk `src/Canvas.tsx` and its static imports not shared with
the entry, raw and gzip level 9, JS and CSS separately; the further dynamic chunks it can load (locales, Mermaid, font
subsetting) summed separately as "not loaded unless used"; the entry's size for context; bytes actually transferred
per scenario by resource type.

## Pass rule (applied mechanically by `run.mts`)

**PASS** iff all of:

- **P1.** Every gated scenario: 0 enforced CSP violation events, 0 reports at the endpoint, 0 CSP console messages.
- **P2.** Every scenario except `control` (`hostile-raw`, `export-svg*` included): 0 requests or WebSockets to
  another origin.
- **P3.** Every gated scenario: at least one font request; every font request same-origin, status 200, content type
  `font/*`; no `document.fonts` face in `error`.
- **P4.** Every gated scenario renders: scene element count equals the converted count; the static canvas has an
  opaque white background pixel and more than 500 but fewer than half its pixels inked; `export-png` returns a
  non-empty blob.
- **P5.** No visible egress control in any state of any gated scenario (initial; in `edit-draw` also the colour
  popover and context menu of a selected node, the main menu, the help dialog, the canvas context menu and any dialog
  the palette shortcuts open); no visible `image`, `embeddable` or `magicframe` tool.
- **P6.** `validateScene` refuses the hostile fixture for each of link, image, embeddable, iframe and files; for 100
  random valid specs `toSkeleton` emits no link and the converted scene passes `validateScene` (the unit tests;
  `run.sh` stops before the browser run if any unit test fails).

**Verdict.** FAIL on recorded evidence takes precedence: P1, P2 and P5 are evaluated on every scenario whatever
happened in it, P3 and P4 on gated scenarios that completed. Otherwise **VOID** iff any of: a step of any scenario
threw (timeout, missing selector, a state in P5 that did not open, a read-back below that was not met); the control
did not show at least 1 enforced event, 1 endpoint report from its document, 1 from its worker, 1 console message
and 1 aborted request to another origin; a gated scenario had report-only events but no endpoint report. Read-backs
(void if unmet, since they test the harness's pointer, not the CSP): `edit-draw` reads back the edge `sets → func` and
a node labelled "New node"; `edit-completion-ru` reads back node `rain` labelled "Осадки" and the edge
`rain → river`. A void run is logged in RESULT.md with its cause and fix, and re-run; the rule, the scenarios'
purpose and the integration never change to make a run non-void. Otherwise **PASS**.

Not part of the rule: `export-svg`, `export-svg-nofonts` and `hostile-raw` violations, element-link controls, whether
the control's data: cursor raised a violation (reported: it says whether the eraser cursor path is observable at all
in headless Chromium), bundle sizes.

## Predictions (recorded before the run)

From reading the bundle (research note section 2.4, and `grep` of `dist/prod` here): `exportToSvg` sets a `style`
attribute (`style-src-attr` violation expected in `export-svg*`); the font-subsetting chunk holds `new Function`
(`script-src` / `unsafe-eval` violation possible in `export-svg`); the eraser cursor is `url(data:image/…)` built from
a canvas (`toDataURL`), so selecting the eraser over the canvas may raise an `img-src` violation and fail P1 in
`edit-draw`; `hostile-raw`: with `validateEmbeddable={false}` no iframe is expected, the image's `data:` file an
`img-src` violation or no load, no request. The font loader always appends `https://esm.sh/...` as a fallback `src`;
it is predicted not to be requested while the self-hosted URL succeeds. Element-link controls ("Add link", "Copy link
to object") are expected in the selection context menu.

## Out of scope / limits

- Chromium only; Firefox and Safari unmeasured. Plain HTTP on `localhost`, not Caddy's HTTPS; `'self'` and every
  directive behave the same, `wss://localhost` is unused.
- The harness, not the app: no app shell, app CSS or other React tree. `git diff --stat ff3e1c53 HEAD -- web` (this
  branch's base) must be empty; RESULT.md records it.
- Only the listed interactions. Paste, drag-and-drop of files, library import, clicking an element link,
  collaboration and text-to-diagram are not exercised (the last three are hidden and covered by P5 only). Creating an
  element link in the UI stays possible; refusing it rests on `validateScene` when a scene is stored or served.
- For the WEB-DIAGRAM spec, not measured here: in the app, Caddy's SPA `try_files` answers a missing
  `/excalidraw-assets/fonts/x.woff2` with `index.html` and status 200; the fonts should be served under `/assets/`
  (404 on a miss) or the font check must read the content type.
- `diagram/v1` limits (12 nodes, 16 edges, 60/40 label characters) and the scene caps (500 elements, 512 KiB) are
  *chosen*, not measured.

## diagram/v1 (pure functions, `src/diagram.ts`, tests in `src/diagram.test.ts`)

`validate(unknown)` (closed shapes, so an unknown field such as `link` is refused; ≤ 12 nodes, ≤ 16 edges; ids unique
across nodes and edges; no dangling or self edge, no duplicate (from, to, rel); every node a concept or a citation;
every edge a citation or a `requires` edge between two concept nodes; labels one line of plain text, trimmed, no
controls, zero-width, separator or bidi characters; acyclic unless `layout: cycle`; `blank` non-empty and only for
`completion`), `layout` (deterministic longest-path layers with one barycentre pass; sequence; circle),
`toSkeleton` / `toExcalidraw` (skeleton API, our ids kept, `customData` provenance, `roughness: 0`, worked diagrams
locked, completion blanks shown as "?", draw role without edges), `fromScene` (labelled shapes and arrows bound at
both ends, labels from `originalText`; a spec node id only while the element id is `<diagram>/<node>`, so a duplicate
is a new node; unbound arrows and free text counted), `validateScene` (only rectangle, ellipse, diamond, arrow, line,
freedraw, text, frame; no `link`, no `files`; caps) and `toText` (English and Russian text equivalent of a graph).
Property tests run the real `convertToExcalidrawElements` under jsdom with a fixed text-metrics stub.

Deviations and gaps to carry into the spec: edges have a required `id` (note 5.1 has none; `blank` names edges by
it); `con:` and `spn:` references are checked for format only, so whether a concept exists in SRV-KB, whether a
`requires` edge is G2-approved and whether a span exists must be checked where the KB is; `validateScene` checks
types, links, files and size only, not numeric fields or `points` (a schema or Excalidraw's `restoreElements` must).

## Files

| File | What |
| --- | --- |
| `package.json`, `package-lock.json` | pinned dependencies, this directory only |
| `src/diagram.ts`, `src/diagram.test.ts`, `src/test-setup.ts` | `diagram/v1` and its tests (jsdom canvas and font stubs) |
| `index.html`, `src/main.tsx`, `src/Canvas.tsx`, `src/harness.css` | the harness page and the integration under test |
| `control/` | the positive control page and worker (no Excalidraw) |
| `fixtures/specs.json`, `fixtures/hostile-scene.json` | synthetic fixtures |
| `run.mts` | server, scenarios, measures, the pass rule; writes `results/<ts>/result.json` and screenshots |
| `run.sh` | `npm ci`, unit tests, typecheck, build, `node run.mts` |
| `compact.mts` | added after run 3: result.json as counts by kind with examples (pass-rule numbers unchanged) |
| `probes/fonts.mjs` | added after run 1: diagnostic probe of the font requests (RESULT.md F1), not part of the rule |

Disclosure: before this pre-registration the harness was built (to typecheck it; Vite printed chunk sizes) and the
unit tests ran. No browser run happened before the round-1 fixes were committed (347964c8). Results: RESULT.md.

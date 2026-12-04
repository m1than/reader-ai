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
| `patch/excalidraw-patch.ts`, `patch/excalidraw-patch.test.ts` | patched build (section below): the patch table, the Vite plugin, its fail-closed tests |

Disclosure: before this pre-registration the harness was built (to typecheck it; Vite printed chunk sizes) and the
unit tests ran. No browser run happened before the round-1 fixes were committed (347964c8). Results: RESULT.md.

---

## Patched build (pre-registration, 2026-12-04)

**Task** (docs/progress.yaml `V.spike.excalidraw-patch`). The run above failed its rule (RESULT.md: F1 to F4). The
owner chose on 2026-12-04 to patch `@excalidraw/excalidraw` 0.18.1 at build time and to keep the app CSP unchanged.
This is a **changed configuration**, so it gets a new pre-registration. It is not a re-roll of the failed run, whose
verdict (FAIL) stands. $0: no model call, no `reader up`, no secret, nothing in `web/` changed, npm installs in this
directory only.

**Question.** With the patch set below applied at build time, does the same harness, under the same CSP, meet
P1 to P6 unchanged, plus P7 (the patch is reproducible and fails closed) and P8 (no regression in what the app needs)?

### What is fixed (unchanged from the first pre-registration)

- The CSP: read from `deploy/Caddyfile` at run time, recorded with its sha256. It must equal the run-3 policy
  (sha256 `40acdb0e…ded54`); `run.mts` stops otherwise.
- The packages and versions in `package.json` and `package-lock.json`. Excalidraw stays at exactly 0.18.1.
- The integration under test: `src/Canvas.tsx`, `src/main.tsx`, `src/harness.css`, `src/diagram.ts`, `fixtures/`,
  `control/`. None of them changes.
- The server, the browser, the scenarios, their steps, the measures, the egress scan and P1 to P6, as in `run.mts`
  at 276f37d4. The only changes to `run.mts` are those listed under "Harness changes".

### The patch set

All patches target the production build that Vite resolves (`dist/prod/` of the package, `production` condition).
They are declared as data, one row per patch, in `patch/excalidraw-patch.ts`. The Vite plugin in `vite.config.ts`
applies them at build time only (`apply: 'build'`); the unit tests and `web/` never see them.

| Id | File (`dist/prod/`) | Finding | Change | Expected matches |
| --- | --- | --- | --- | --- |
| `font-fallback-push` | `chunk-K2UTITRG.js` | F1 | `createUrls` no longer appends `new URL(n, ASSETS_FALLBACK_URL)`: each `FontFace` gets only the self-hosted URL(s) from `EXCALIDRAW_ASSET_PATH` | 1 |
| `font-fallback-const` | `chunk-K2UTITRG.js` | F1 | the `ASSETS_FALLBACK_URL` value (the `https://esm.sh/…` template) becomes `null`, so no `esm.sh` string is left in the bundle | 1 |
| `module-img-data` | `chunk-K2UTITRG.js` | F2 | the four module-level `<img>.src = \`data:${H.svg},${encodeURIComponent('<svg…>')}\`` (two of them written with a space after the comma) become `src = "<base>assets/excalidraw-patch/<sha256-12>.svg"`. The SVG bytes are decoded from the original literal at build time and emitted as files | 4 |
| `eraser-cursor` | `chunk-K2UTITRG.js` | F3 | the **body of the eraser cursor function** `Yb` (canvas → `toDataURL` → `url(data:…) 10 10`) becomes `Jb(e, mo.CROSSHAIR)`. `Yb` has two callers, the cursor function's eraser branch and, exported as `cd`, `index.js` when the theme changes with the eraser active; patching the body covers both | 1 |
| `laser-cursor` | `chunk-K2UTITRG.js` | F3 (not observed: the laser tool is in the hidden "more tools" menu, but a shortcut may reach it) | the laser branch sets `crosshair` instead of `url(data:image/svg+xml…)` | 1 |
| `image-preview-cursor` | `index.js` | F3 (not observed: the image tool is off) | the pending-image cursor `url(<data URL>) 4 4` is no longer set | 1 |
| `css-data-urls` | `index.css` | F3 (the 16 × 16 PNG is the transparency checkerboard of the colour swatches, not a cursor) | every `url(data:…)` and `url('data:…')` (5 identical base64 PNGs; 2 SVGs in single quotes, the dropdown icon light and dark, one with `%23` escapes) becomes `url("<base>assets/excalidraw-patch/<sha256-12>.<ext>")`, decoded and emitted the same way | 7 |
| `context-menu-library` | `index.js` | F4 | `addToLibrary` (`jp`) is removed from the selection context menu list (`…,$e,jp,$e,…` → `…,$e,…`) | 1 |
| `context-menu-copy-svg` | `index.js` | `exportToSvg` (run 3: 9 `style-src-attr`, 1 `unsafe-eval`) | `copyAsSvg` (`vc`) is removed from both context-menu lists (`r.push(wc,vc)` → `r.push(wc)`; `[Qp,$e,wc,vc,Tc` → `[Qp,$e,wc,Tc`) | 2 |

Not patched, by design:

- **`exportToSvg`.** The integration never calls it. The harness still calls it in the reported scenarios
  `export-svg` and `export-svg-nofonts`, so the report shows what remains (predicted: `style-src-attr`, and
  `unsafe-eval` with fonts inlined).
- **Element links** ("Add link", Cmd+K, "Copy link to object"). They are reported, not gated, as before.
- **Image elements and `iframe` elements.** A raw scene with them still reaches the CSP (`hostile-raw`, reported).
  `validateScene` is the intended line against `link`, `image`, `embeddable` and `iframe` elements and `files`, on
  every scene that is stored, served, pasted or imported. **P6 proves the function only**; this harness never calls
  it on paste, import or change (`src/Canvas.tsx` has no `onPaste` or `onChange`), so where it is called is
  unmeasured (Limits).

**How the patch applies, and how it fails closed.** The plugin owns the `load` hook (`enforce: 'pre'`) for the three
target files, so it patches the bytes on disk, not the output of another plugin. On each build:

1. the installed package's `package.json` must say version `0.18.1`;
2. each target file's sha256 must equal the value pinned in the patch table (the files `npm ci` installs from
   `package-lock.json`): `chunk-K2UTITRG.js` `72b54e8e9b3c17c69f1dd5e40203bfaed62313bc611b86ecb8a1625a12562e51`,
   `index.js` `7f651063487849c79a8cdedc3aa6bd04c6b0c717ee63959116f1f12dbc0a51b8`, `index.css`
   `e72092760bae272ebe075bdadaff7f82909d318c5d819313185b19e99be31e49`;
3. each row's anchor (an exact string, or a regex for the two decode-and-emit rows) must match exactly the expected
   number of times;
4. at `buildEnd`, every row must have been applied, and the module graph (`this.getModuleIds()`) is walked: every
   module whose path lies under any `@excalidraw/excalidraw/dist/` must lie in the one pinned root's `dist/prod/`,
   carry no query or `\0` prefix, and each of the three targets must have been loaded exactly once, by the plugin.
   This closes the bypasses an anchor count cannot see: a query-suffixed id, `dist/dev/` under another mode, a
   second (nested or aliased) copy of the package;
5. at `generateBundle`, no emitted JS or CSS file may contain `esm.sh`, and no emitted CSS file may match
   `/url\(\s*["']?\s*data:/i` (any quote form).

The asset URLs use `<base>` = the resolved `config.base` (`/` here, as in `web/`). Vite is expected to warn that the
root-absolute `url("/assets/excalidraw-patch/…")` in CSS "didn't resolve at build time"; it leaves them as written.

Any failure throws, and `vite build` exits non-zero. The plugin writes the applied rows, their match counts, the file
hashes and the emitted asset names to `dist/.vite/excalidraw-patch.json`, and `run.mts` copies it into `result.json`.
The emitted files come from the package's own bytes, at build time. Nothing generated is committed.

### Harness changes (the only ones)

- `run.mts` reads `dist/.vite/excalidraw-patch.json` and records it, and names the run `excalidraw-csp/patched`. It
  stops if the manifest is missing or if any row is not applied.
- `edit-draw` records how many `freedraw` elements remain right after the eraser drag (reported, not gated: 0 shows
  the eraser still erases with the CSS cursor; a non-zero count cannot tell a broken eraser from a pointer miss, since
  run 3 took no baseline).
- In the two context-menu states of `edit-draw` (`selection_context_menu`, `canvas_context_menu`), the scan also
  records the visible menu items' labels.
- Every scenario records its requests under `assets/excalidraw-patch/` (status, content type), and, after load, a
  reported probe loads each emitted asset as `new Image()` and records `naturalWidth`.
- `run.mts` applies P7(c) and P8 below.
- `vite.config.ts` registers the plugin and adds `patch/**/*.test.ts` to the Vitest include. `run.sh` is unchanged:
  `npm ci`, unit tests (now also the patch tests), typecheck, build, run.

### Pass rule (patched build)

**PASS** iff all of:

- **P1 to P6**, exactly as in the first pre-registration and computed by the same code.
- **P7. The patch is reproducible from a pinned version and fails closed.**
  - (a) The build applied every row with its expected count, to files with the pinned sha256, of version 0.18.1
    (the manifest; `run.mts` stops without it).
  - (b) Unit tests (`patch/excalidraw-patch.test.ts`, run by `run.sh` before the build): the table applies cleanly to
    the installed files; applying it to a target with one anchor altered, to a target with a different sha256, or
    with a missing target throws; the module-graph check of step 4 throws for a query-suffixed target id, for a
    `dist/dev/` id and for a module of a second package root; the CSS check of step 5 catches `url(data:`,
    `url('data:` and `url("data:` (and upper case); the decoded SVGs start with `<svg` and the decoded PNG with the
    PNG signature.
  - (c) `run.mts` scans `dist/`: 0 occurrences of `esm.sh` in JS and CSS; 0 matches of `/url\(\s*["']?\s*data:/i`
    in CSS.
- **P8. No regression in what the app needs.**
  - (a) P4 as stated: render, element counts, ink, white corner, PNG export blob.
  - (b) The read-backs: `edit-draw`, the edge `sets → func` and the node "New node"; `edit-completion-ru`, node
    `rain` labelled "Осадки" and the edge `rain → river`.
  - (c) Every scenario step that completed in run 3 completes here: run 3 proved the harness's pointer and selector
    path on these exact steps, so **a thrown step, including an unmet read-back, is a FAIL here, not a VOID**.
  - (d) 0 `page_errors` (uncaught exceptions) in every gated scenario (run 3: 0 everywhere).
  - (e) Every request under `assets/excalidraw-patch/` in a gated scenario: same-origin, 200, `image/svg+xml` or
    `image/png`.
  - (f) The recorded context-menu items contain neither "Add to library" nor "Copy to clipboard as SVG".
  - P3 also covers the self-hosted fonts: at least one font request per gated scenario, all same-origin, 200,
    `font/*`, no face in `error`.

**Verdict.** FAIL on recorded evidence takes precedence. VOID only for: an unproven control, a silent endpoint (a
gated scenario with report-only events but no endpoint report), or a failure before the first scenario starts
(server, browser launch). Otherwise PASS. A void run is logged with its cause and fix and re-run; the patch set, the
rule and the integration never change to make a run non-void. A patch change after the first complete run is a
remedy: it may be reported, labelled "remedy, not pre-registered", and does not change the verdict.

### Predictions (recorded before the run)

- F1: 0 `font-src` violations; 0 requests to `esm.sh`; 1 to 2 font requests per page (Excalifont; Cyrillic subsets
  in the ru-RU scenarios).
- F2: 0 `img-src data` events at load; 4 same-origin requests for `assets/excalidraw-patch/*.svg`, status 200.
- F3: 0 cursor events in `edit-draw` and `edit-completion-ru`; the checkerboard PNG and the dropdown SVGs are
  requested only when the swatches or a `<select>` render.
- F4: no "Add to library" in the selection context menu, which still opens.
- `export-svg*` (reported): the same `style-src-attr` events as run 3 (9), and `unsafe-eval` (1) with fonts inlined;
  no `font-src`.
- `hostile-raw` (reported): only the image's `data:` file events (2); the `iframe` still renders as a sandboxed
  `srcdoc`.
- Bundle: the lazy chunk changes by less than 1 KB gzipped; the emitted assets add 7 to 8 small files, a few KB in all.
- Overall: **PASS** is the prediction, with this risk: a `data:` or cross-origin path that run 3 did not exercise.
  This run does not exercise new paths either, so a PASS says nothing about them (Limits).

### Limits (in addition to the first pre-registration's)

- The patch targets minified identifiers (`jp`, `vc`, `wc`, `Qp`, `Tc`, `$e`) of one build of 0.18.1. Any other
  version needs a new table; the sha256 pins make that a build error, not a silent miss.
- Paths not exercised by the harness keep their behaviour: paste, drag-and-drop, the laser and image tools by
  shortcut, the library sidebar by keyboard (RESULT.md, reviewer observations), `exportToSvg`.
- **A PASS says nothing about in-session paste or import** of `link`, `image`, `embeddable` or `iframe` elements:
  they render before any validation unless the integration calls `validateScene` on paste and import (and guards
  in-session link creation). The `iframe`-as-`srcdoc` path is untouched by the patch. The ADR and the WEB-DIAGRAM
  spec must close this.
- `apply: 'build'`: `vite dev`, Storybook's dev server and Vitest stay unpatched and will still show the run-3
  violations. A Storybook build of the app needs the plugin too. A PASS means "clean in the production build", not
  "clean in every mode".

### Disclosure

Before writing this section, the package's `dist/prod` was read (`grep`) to find the patch anchors, and `npm ci` ran
in this directory. No build of the patched configuration and no browser run happened before this section was
committed and reviewed.

Review: one deep-reviewer round on 626868b3, VERDICT changes, 5 blocking, all fixed in this revision: (1) the CSS
`data:` check now covers every quote form; (2) the module-graph walk at `buildEnd` closes bypasses by query, mode or
a second copy; (3) the eraser row patches the body of `Yb`, which has two callers; (4) a thrown step or a page error
is a FAIL under the patched build, not a VOID; (5) P6 is stated as proving the function only, with the paste and
import gap in Limits. Non-blocking items taken: sha256 pins written here, asset request and `naturalWidth` records,
context-menu items recorded and gated (P8(f)), the eraser count's missing baseline stated, the build-only limit,
`config.base`, the two `data:` literal forms.

# Spike: excalidraw-csp (pre-registration)

**Task** (docs/progress.yaml `V.spike.excalidraw-csp`): step 1 and the pure part of step 2 of slice S1 in
[docs/research/visual-learning-excalidraw-2026-12.md](../../docs/research/visual-learning-excalidraw-2026-12.md)
section 7.1. $0: no model call, no `reader up`, no secret, nothing outside this directory installed, nothing in
`web/` changed. Spike code: never imported by shipped code.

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
| Server | `run.mts`: Node `http` on `127.0.0.1`, pages opened as `http://localhost:<port>` (so `'self'` is that origin). Every response carries the CSP above (enforced), the same policy as `Content-Security-Policy-Report-Only` plus `report-uri /__csp-report` (so violations in workers, which no document event sees, still reach the endpoint), `nosniff` and `no-referrer`. `dist/` is the app; `/excalidraw-assets/fonts/*` is the package's own `dist/prod/fonts` |
| Browser | Chromium (Playwright's build), headless, 1280 × 900, a fresh context per scenario. A context route aborts and counts every request to another origin, so nothing leaves the machine |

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

Gated scenarios count toward the pass rule; reported ones give numbers only.

| Scenario | Gated | Scene | What the harness does |
| --- | --- | --- | --- |
| `view-worked` | yes | `worked-en` (7 nodes, 8 edges, flow-lr), view mode | load, fonts ready, scroll, Ctrl+wheel zoom |
| `view-max-ru` | yes | `max-ru` (12 nodes, 16 edges, layers, Cyrillic), view mode, `langCode` ru-RU (a lazy locale chunk) | load, scroll |
| `edit-draw` | yes | `draw-en` (5 nodes, edges hidden), edit mode | an arrow from Sets to Functions; a new rectangle labelled "New node"; a click on every visible toolbar tool with the pointer over the canvas; a free-draw stroke; the eraser over it; a free text; undo, redo; the main menu, the help dialog (`?`), the command palette (Ctrl/Cmd+/), the context menu |
| `edit-completion-ru` | yes | `completion-ru` (cycle, one blanked node, one blanked edge), edit mode, ru-RU | type "Осадки" into the blank node; draw the missing edge |
| `export-png` | yes | `worked-en`, view mode | `exportToBlob({mimeType: 'image/png'})` |
| `export-svg` | no | as above | `exportToSvg` with fonts inlined (subsetting worker) |
| `export-svg-nofonts` | no | as above | `exportToSvg({skipInliningFonts: true})` |
| `hostile-raw` | no | `fixtures/hostile-scene.json` loaded **raw** (validator bypassed): an element link, an image with a `data:` file, a YouTube embeddable, an iframe | load, wait; observes the CSP as the second line |

All fixtures are synthetic (`fixtures/`), no book text.

## Measures

Per scenario: CSP violations from three sources — `securitypolicyviolation` events in the document with disposition
`enforce`, reports received by `/__csp-report` during the scenario, console messages matching
`Content Security Policy|Refused to`; every request URL and origin (data: and blob: excluded; they are not requests to
an origin); font requests under `/excalidraw-assets/fonts/` with status and bytes; `document.fonts` faces loaded and
failed; elements in the scene vs expected; non-background pixels on the static canvas; the scene read back with
`fromScene`; visible "egress controls" in each UI state reached: anchors whose href is another origin, and buttons,
menu items, options and labels whose text matches
`collaborat|share|librar|excalidraw\+|sign ?up|text to diagram|mermaid|web embed|embed|wireframe|generate|export|save to|github|discord|twitter|blog|documentation|youtube`;
the visible toolbar tools.

Bundle (reported): from the Vite manifest, the lazy chunk `src/Canvas.tsx` and its static imports not shared with
the entry, raw and gzip level 9, JS and CSS separately; the further dynamic chunks it can load (locales, Mermaid, font
subsetting) summed separately as "not loaded unless used"; the entry's size for context; bytes actually transferred
per scenario by resource type.

## Pass rule (applied mechanically by `run.mts`)

**PASS** iff all of:

- **P1.** Every gated scenario: 0 enforced CSP violation events, 0 reports at the endpoint, 0 CSP console messages.
- **P2.** Every scenario, gated or not (`hostile-raw` included): 0 requests to another origin.
- **P3.** Every gated scenario: at least one font request, every font request same-origin with status 200.
- **P4.** Every gated scenario renders: scene element count equals the converted count, more than 500 non-background
  pixels on the static canvas; `edit-draw` reads back the drawn edge `sets → func` and a node labelled "New node";
  `edit-completion-ru` reads back node `rain` labelled "Осадки" and the edge `rain → river`; `export-png` returns a
  non-empty blob.
- **P5.** No visible egress control in any state of any gated scenario (initial; in `edit-draw` also main menu, help
  dialog, command palette, context menu, each of which must have opened); no visible `image`, `embeddable` or
  `magicframe` tool.
- **P6.** `validateScene` refuses the hostile fixture for each of link, image, embeddable, iframe and files, and
  `toSkeleton` never emits a link (the unit tests; `run.sh` stops before the browser run if any unit test fails).

**FAIL** otherwise, listing each failed clause. **VOID** iff a gated scenario's harness step throws (timeout,
selector, harness bug): a void run is logged in RESULT.md with its cause and fix, and re-run; the rule, scenarios and
integration never change to make a run non-void.

Not part of the rule: `export-svg`, `export-svg-nofonts` and `hostile-raw` violations (reported); bundle sizes.

## Predictions (recorded before the run)

From reading the bundle (research note section 2.4, and `grep` of `dist/prod` here): `exportToSvg` sets a `style`
attribute (`style-src-attr` violation expected in `export-svg*`); the font-subsetting chunk holds `new Function`
(`script-src` / `unsafe-eval` violation possible in `export-svg`); the eraser and image-tool cursors are
`url(data:image/…)` built from a canvas (`toDataURL`), so selecting the eraser over the canvas may raise an `img-src`
violation and fail P1 in `edit-draw`; `hostile-raw` should show `frame-src` and `img-src` violations and no request.
The font loader always appends `https://esm.sh/...` as a fallback `src`; it is predicted not to be requested while
the self-hosted URL succeeds.

## Out of scope / limits

- Chromium only; Firefox and Safari unmeasured. Plain HTTP on `localhost`, not Caddy's HTTPS; `'self'` and every
  directive behave the same, `wss://localhost` is unused.
- The harness, not the app: no app shell, app CSS or other React tree. WEB-UI INV-UI-4 is not re-run: this spike
  changes nothing in `web/` (checked with `git diff --stat main -- web` in RESULT.md); the integration's own INV-UI-4
  run belongs to the WEB-DIAGRAM spec.
- Only the listed interactions. Paste, drag-and-drop of files, library import, clicking an element link,
  collaboration and text-to-diagram are not exercised (the last three are hidden and covered by P5 only).
- `diagram/v1` limits (12 nodes, 16 edges, 60/40 label characters) and the scene caps (500 elements, 512 KiB) are
  *chosen*, not measured.

## diagram/v1 (pure functions, `src/diagram.ts`, tests in `src/diagram.test.ts`)

`validate(unknown)` (closed shapes, so an unknown field such as `link` is refused; ≤ 12 nodes, ≤ 16 edges; ids unique
across nodes and edges; no dangling or self edge; every node a concept or a citation; every edge a citation or a
`requires` edge between two concept nodes; acyclic unless `layout: cycle`; `blank` only for `completion`),
`layout` (deterministic longest-path layers with one barycentre pass; sequence; circle), `toSkeleton` / `toExcalidraw`
(skeleton API, our ids kept, `customData` provenance, `roughness: 0`, worked diagrams locked, completion blanks shown as
"?", draw role without edges), `fromScene` (labelled shapes and arrows bound at both ends; unbound arrows and free
text counted), `validateScene` (only rectangle, ellipse, diamond, arrow, line, freedraw, text, frame; no `link`, no
`files`; caps) and `toText` (English and Russian text equivalent of a graph). Property tests run the real
`convertToExcalidrawElements` under jsdom with a fixed text-metrics stub.

## Files

| File | What |
| --- | --- |
| `package.json`, `package-lock.json` | pinned dependencies, this directory only |
| `src/diagram.ts`, `src/diagram.test.ts`, `src/test-setup.ts` | `diagram/v1` and its tests (jsdom canvas and font stubs) |
| `index.html`, `src/main.tsx`, `src/Canvas.tsx`, `src/harness.css` | the harness page and the integration under test |
| `fixtures/specs.json`, `fixtures/hostile-scene.json` | synthetic fixtures |
| `run.mts` | server, scenarios, measures, the pass rule; writes `results/<ts>/result.json` and screenshots |
| `run.sh` | `npm ci`, unit tests, typecheck, build, `node run.mts` |

Disclosure: before this pre-registration the harness was built once (to typecheck it; Vite printed chunk sizes) and
the unit tests ran. No browser run happened before it was committed.

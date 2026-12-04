# Visual learning with Excalidraw: hub → course → lesson → thinking moment (research, 2026-12-04)

Input: the owner's idea (2026-12-04, paraphrased from Russian): a convenient API to Excalidraw, so that when the learner
works through a lesson with the tutor, the right diagram is in front of their eyes at the questions and patterns where
they have to think; staged knowledge absorption at the level of the hub, a course and one lesson, with visualisation
and adaptation to the learner.

This note checks the idea against the repository (V/wave3), the Excalidraw package as published, and the learning
science. It decides nothing: ADRs, specs and priorities are the owner's. Every number is either sourced or marked
**hypothesis**. "Measured here" means measured by this research pass on 2026-12-04 at $0 (no model call); those
measurements are of the npm tarball, not of a reader-ai build.

## 0. Summary

- **Yes, with one constraint that shapes everything: the model never draws.** Models and tools emit a small,
  checkable diagram spec (`diagram/v1`: nodes, typed edges, citations); code turns it into Excalidraw elements. This is
  the same split ADR-0041 uses for diagnosis (rules decide, the model only phrases) and the one the tutor already uses
  for citations (code checks them).
- **Where diagrams pay off is the learner drawing, not the learner looking.** Constructing concept maps beats studying
  them (g = 0.72 vs 0.43, Schroeder et al. 2018); learner drawing beats controls with a median d = 0.40 (Fiorella &
  Mayer 2016). Excalidraw's value over a plain SVG renderer is exactly that it is an editable canvas whose scene is
  JSON the server can read back without vision.
- **Adaptation by concept state (ADR-0041)** maps cleanly onto diagram roles: `new` → worked diagram; `learning` →
  completion diagram (some labels blanked); `gap` → redraw-from-memory in the review session; `mastered` → no diagram
  (expertise reversal, Kalyuga et al. 2003). Every variant is a deterministic view of one G2-approved diagram, so no
  content is regenerated (ADR-0041 C1 holds). Two parts of it do need a new proposed ADR (section 6).
- **First slice ($0 model cost):** a CSP/bundle spike for Excalidraw under the app's real CSP; a `diagram/v1` →
  Excalidraw converter with a text equivalent; one "draw the dependencies" thinking moment per lesson built from the
  already G2-approved `requires` edges (SRV-KB) and self-graded against them. Compile-time worked diagrams come second,
  behind a cost spike like `prerequisites-cost`.

## 1. Where reader-ai stands today (repository facts)

| Fact | Source |
| --- | --- |
| ADR-0013's rendering matrix lists **Mermaid** (`securityLevel: strict`) for diagrams; WEB-RENDER defers Mermaid to stage 4b | `docs/adr/0013-frontend-and-rendering.md`; `spec/modules/WEB-RENDER.yaml` `defers` |
| `image/svg+xml` is never turned into a blob: the code review measured in Chromium that an SVG blob URL opened top-level runs its script in the app origin with the session. Raster images keep blob URLs | `spec/modules/WEB-RENDER.yaml` header |
| The app CSP is `default-src 'self'; img-src 'self' blob:; connect-src 'self' wss://localhost; frame-src 'none'; object-src 'none'; …` — no `'unsafe-inline'` for styles, no `'unsafe-eval'`, no `data:` images, no frames | `deploy/Caddyfile`, site `localhost` |
| WEB-UI INV-UI-4 checks in a browser that the app needs no `style-src 'unsafe-inline'` | `spec/modules/WEB-RENDER.yaml` design notes |
| The tutor is one model call with **no tools**; agent-proxy refuses a request carrying tools; answers render as plain text with no image (VEC-TUTOR-6) | `spec/modules/SRV-TUTOR.yaml` |
| Tutor cost about $0.046 per question; 92–310 output tokens measured | SRV-TUTOR review notes (spike tutor-call, tutor-chunks) |
| Concepts: `con:` ids with aliases and a `requires` DAG, approved at G2, cycle check in code | `spec/modules/SRV-KB.yaml` (approved) |
| Learner model: graded `diagnostic`/`check` items naming one concept; answer types `choice`, `number`, `exact`, `self`; `learner_events.kind` ∈ {answer, recall_rating, lab_run, dispute, decline, session_start, session_end}; `detail` never model-written; states new/learning/gap/mastered; route-only adaptation with two v1 actions (review session, recall) | `docs/adr/0041-…md` (accepted 2026-12-04) |
| Lesson workflow constant: start (`diagnostic`) → explain (`route`, `explain`, `changed`, `erratum`, `tradeoff`) → practice (`lab`) → check (`check`) → review | ADR-0041 Decision 9 |
| Compile pipeline: draft → rules → lab_verification → fact_check (one verdict per claim) → adversarial_review → revise, ≤ 3 loops, $8 cap per lesson; draft output up to 17,591 tokens, $0.30–0.61 per draft on L02 | `server/src/reader/pipeline/stages.yaml`; ADR-0039 |
| learner-rules part 1 (simulated): the re-check cap of 5 is saturated (4.81 served per study day, 96% of days hit it) | `spikes/learner-rules/RESULT.md` |
| Web stack: React 19.3, Vite 8, Storybook 10, Vitest; a lesson view in `web/src/notebook/LessonView.tsx`, tutor panel in `web/src/tutor/AskPanel.tsx` | `web/package.json`, `web/src` |

Consequence: any canvas must (1) run under that CSP unchanged, (2) never produce an SVG blob, (3) never let model
output become markup or a link, (4) keep learner data out of traces (ADR-0041 Decision 2).

## 2. Excalidraw as a component and a format

### 2.1 Package facts

| Item | Value | Source |
| --- | --- | --- |
| Stable version | `@excalidraw/excalidraw` **0.18.1**, published 2026-04-20; `next` builds (`0.18.0-<hash>`) are published almost daily, latest 2026-12-01 | npm registry, read 2026-12-04 |
| License | MIT | npm registry |
| React | peer `^17.0.2 \|\| ^18.2.0 \|\| ^19.0.0` — fits React 19.3 | npm registry |
| Unpacked size | 46.8 MB (all builds, types, locales, fonts) | npm registry |
| `dist/prod` | 17 MB, of which fonts 13 MB (woff2, loaded per family used) | measured here |
| Eager JS (gzip, before app bundling) | `index.js` 155 KB + `chunk-K2UTITRG.js` 152 KB + small chunks ≈ 10 KB; `index.css` 145 KB raw; plus bare-import deps bundled by Vite (roughjs, jotai, radix popover/tabs, perfect-freehand, …) | measured here (`gzip -c \| wc -c`) |
| Lazy JS | font-subsetting chunk 743 KB gzip (loaded only by `subset-*.chunk.js`, i.e. export with inlined fonts); `@excalidraw/mermaid-to-excalidraw` imported with `import()`; 55 locale files with `import()` | measured here |
| SSR | Not needed (Vite SPA). The component takes 100% of its container, which needs non-zero size | [installation docs](https://plus.excalidraw.com/docs/sdk/excalidraw/installation) |
| Fonts | Downloaded from a CDN by default; self-host by copying `dist/prod/fonts` and setting `window.EXCALIDRAW_ASSET_PATH`. The code **always appends** `https://esm.sh/@excalidraw/excalidraw@<v>/dist/prod/` as a fallback URL | docs as above; `chunk-K2UTITRG.js` (`ASSETS_FALLBACK_URL`), measured here |

**Hypothesis:** with `React.lazy` on the diagram component only, a lesson without diagrams pays nothing and a lesson
with one pays ≈ 0.35–0.45 MB gzip JS + 145 KB CSS once. The spike in section 7 measures the real Vite delta.

### 2.2 Scene format

A scene file is `{type: "excalidraw", version: 2, source, elements, appState, files}` (`ExportedDataState` in
`dist/types/excalidraw/data/types.d.ts`). Every element has `id`, `type`, `x`, `y`, `width`, `height`, `angle`,
stroke and fill fields, `roughness`, `groupIds`, `frameId`, a fractional `index`, `boundElements`, `link`, `locked`
and an optional `customData: Record<string, any>`. Text has `containerId` (a label inside a shape); arrows have
`startBinding` / `endBinding` pointing at element ids, and `elbowed` (`dist/types/excalidraw/element/types.d.ts`,
read here).

What matters for reader-ai:

- **The graph is recoverable without vision.** Shapes with bound text give labelled nodes; arrows with both bindings
  give directed edges. A learner's drawing can be read back as (labels, edges) by code. Unbound arrows and free text
  are the noise to handle (count them, ask the learner to connect them).
- **`customData`** can carry `{concept: "con:…", cite: "spn:…", diagram: "<id>", role}` on every element, so a
  reference diagram keeps its provenance through edits.
- **Dangerous element kinds and fields:** `embeddable`/`iframe` (YouTube, Vimeo, Figma… are in the bundle's allow-list,
  measured here), `image` (data URLs in `files`), and `link` on any element. All three must be rejected by a validator
  on every scene the server stores or serves. CSP (`frame-src 'none'`, no `data:` in `img-src`) blocks them anyway;
  the validator is the first line, the CSP the second.

### 2.3 Programmatic creation

- `convertToExcalidrawElements(skeletons, {regenerateIds})` turns a simplified skeleton into full elements. Shapes
  need `type`, `x`, `y`; `label: {text}` creates a bound text container sized to fit; arrows bind with
  `start/end: {id}` to existing shapes or `{type}` to create one; frames group children by id. `regenerateIds`
  defaults to **true** — pass `false` to keep our ids. The docs say the API "is in beta and may change"
  ([skeleton API](https://plus.excalidraw.com/docs/sdk/excalidraw/api/excalidraw-element-skeleton)).
- **Layout is the caller's job**: the skeleton needs `x`, `y`. Options: our own layered layout for small DAGs, or
  route through Mermaid (next item).
- `@excalidraw/mermaid-to-excalidraw` **3.6.0** (2026-11-04, MIT) parses and lays out flowcharts (incl.
  `swimlane-beta`), sequence, class, ER, state, Gantt, quadrant and timeline diagrams into editable elements; "Other
  types are inserted as an image". 3.x has **no Mermaid runtime** (its own parser/layout, "Pele"); it needs
  `DOMParser`, so it runs in a browser or jsdom; invalid syntax throws
  ([repo README](https://github.com/excalidraw/mermaid-to-excalidraw)). Note: Excalidraw 0.18.1 itself still pins
  mermaid-to-excalidraw 2.2.2, which depends on `mermaid ^11.12.1` (npm registry) — loaded lazily, but a second copy if
  we also import 3.6.0.

### 2.4 Export

`exportToSvg({elements, appState, exportPadding, files})` → `SVGElement`; `exportToBlob({…, mimeType})` → PNG/JPEG/WebP
blob; `exportToCanvas`; `appState.exportEmbedScene` embeds the scene in the SVG/PNG
([export utils](https://plus.excalidraw.com/docs/sdk/excalidraw/api/utils/export)). For reader-ai: render in the
read-only component (`viewModeEnabled`) or as a PNG blob; never as an SVG blob (WEB-RENDER). Two CSP risks found in
the bundle (measured here, effect unmeasured): `exportToSvg` sets `setAttribute("style","white-space: pre;")` on text
(a `style-src-attr` violation under our CSP), and the font-subsetting chunk contains `new Function` (blocked without
`'unsafe-eval'`); the code also has `skipInliningFonts`, which may avoid that path. The spike checks both.

### 2.5 Hard-coded network endpoints in the bundle (measured here)

`json.excalidraw.com` (share-link upload), `oss-ai.excalidraw.com` (text-to-diagram AI), `oss-collab.excalidraw.com`,
`libraries.excalidraw.com`, a Firebase `…cloudfunctions.net/libraries` URL, `esm.sh` (font fallback), and embed hosts.
`connect-src 'self'` blocks all of them; the integration must also hide the UI that calls them (`UIOptions`
canvas actions export/load/save off, no collaboration trigger, no TTD dialog, no library browser). Book content of
`personal-use` material must never leave the host (ADR-0039 B8), so this is a requirement, not a nicety.

### 2.6 Collaboration

Excalidraw's live collaboration is a separate server (excalidraw-room) and the hosted `oss-collab` endpoint; nothing in
the package works without one. reader-ai's paired study (ADR-0016) would need its own relay; out of scope here.

### 2.7 Existing MCP servers and LLM-to-Excalidraw tools

| Tool | What it is | Fit for reader-ai |
| --- | --- | --- |
| [excalidraw/excalidraw-mcp](https://github.com/excalidraw/excalidraw-mcp) (official, MIT, created 2026-02-04, last push 2026-03-24, ~5.7k stars; GitHub API read 2026-12-04) | An **MCP App**: tools `read_me` (a format cheat-sheet: palette, element examples; "Do NOT call it again"), `create_view` (a JSON string of raw Excalidraw elements, ≤ 5 MB, streamed into a UI with draw-on animation, with `restoreCheckpoint`/`delete` pseudo-elements for incremental edits), `export_to_excalidraw` (encrypts and uploads to excalidraw.com), `save_checkpoint`, `read_checkpoint` (`src/server.ts`, read here) | Not usable as is: the tutor has no tools, export egresses to a third party, and the model writes raw coordinates. Worth copying: the cheat-sheet-once pattern and checkpointed incremental edits |
| [Excalidraw+ MCP](https://plus.excalidraw.com/docs/mcp) (hosted, OAuth/API key, stateless streamable HTTP) | Creates scenes from **Mermaid or a semantic JSON description**; has **layout checks** (text overflow, arrows crossing shapes, overlaps) and screenshots for visual review | Not usable (third-party workspace). Its design is the evidence: the vendor itself moved from raw elements to semantic input plus code-side layout checks |
| yctimlin/mcp_excalidraw (community) | Canvas toolkit for coding agents | Same objections |

**Reliability of model-generated diagrams.** DIAGRAM-FAIL-BENCH (630 Mermaid tasks, 21 types; NeurIPS 2026 listing)
reports that outputs "may render while violating task-critical structural constraints"; on a 70-task subset, verifier
iteration raised executable success from 51.43% to 60.00% and a retrieval-augmented repair reached 95.71% (descriptive,
not causal) ([listing](https://neurips.cc/virtual/2026/173008)). MermaidSeqBench (132 samples) reports "significant
capability gaps" ([arXiv 2511.14967](https://arxiv.org/abs/2511.14967)). Reading **hand-drawn** diagrams is weaker
still: SketchJudge (1,015 student drawings; geometry, physics, charts, flowcharts) finds "even advanced MLLMs lag
significantly behind humans" ([arXiv 2601.06944](https://arxiv.org/abs/2601.06944)). Implication: (1) generate a
constrained spec, validate by code, lay out by code; (2) read learner drawings from scene JSON, never from pixels.

**Alternative canvas.** tldraw has better canvas accessibility (shape announcements, keyboard navigation between
shapes; [tldraw a11y](https://tldraw.dev/sdk-features/accessibility)) but needs a license key in production on a
non-loopback HTTPS domain, otherwise it stops rendering after 5 s ([license key](https://tldraw.dev/sdk-features/license-key)).
v1 on `localhost` would work; the VPS step would need a paid or discretionary hobby license (watermarked). Excalidraw
(MIT) has no such gate. This note assumes Excalidraw, as the owner asked.

## 3. Learning science for visuals

| Principle | Evidence | Rule for reader-ai |
| --- | --- | --- |
| Dual coding / multimedia: words + graphics beat words alone | Clark & Paivio 1991 (doi:10.1007/BF01320076); Mayer 2021, *Multimedia Learning* 3rd ed.; Noetel et al. 2022 overview of 29 reviews, 1,189 studies, 78,177 participants: 11 principles with significant positive effects, contiguity and signalling among the largest (doi:10.3102/00346543211052329) | Diagrams where the content is **relational** (causes, flows, dependencies, structures); Larkin & Simon 1987: diagrams help by grouping related information by location (doi:10.1111/j.1551-6708.1987.tb00863.x) |
| Spatial/temporal contiguity (no split attention) | Ginns 2006 d = 0.85, 95% CI 0.68–1.02 (as reported by Beege et al. 2019, doi:10.3389/feduc.2019.00086; Ginns doi:10.1016/j.learninstruc.2006.10.001); Schroeder & Cenkci spatial contiguity g = 0.63 (58 comparisons) | The diagram sits **next to** the cell or question it serves, not in a separate tab; tutor diagrams appear in the answer, not in a modal |
| Signalling | Schneider et al. 2018: retention g+ = 0.53, transfer g+ = 0.33 (103 studies; secondary summary, doi:10.1016/j.edurev.2017.11.001); Alpizar et al. 2020 d = .38; Mayer's median d = 0.70 (secondary) | Highlight the node(s) the current question is about; one accent colour (fits Calm) |
| Coherence / seductive details | Rey 2012 (doi:10.1016/j.edurev.2012.05.003; not re-fetched); Butcher 2006: simplified diagrams supported inference better than detailed ones (doi:10.1037/0022-0663.98.1.182; not re-fetched) | Small diagrams: **≤ 12 nodes, ≤ 16 edges** (*chosen*, hypothesis); no decorative diagrams; every node is a concept or a cited entity of this lesson |
| Redundancy | Mayer's median d for not adding redundant on-screen text ≈ 0.10 (secondary); Adesope & Nesbit 2012, *J. Educ. Psychol.* 104(1), 250–263, 48 effects (overall value not re-fetched) | The text equivalent (accessibility) is collapsed by default, not printed under the diagram |
| Worked examples, then fading | Sweller & Cooper 1985 (doi:10.1207/s1532690xci0201_3); Renkl & Atkinson 2003 (doi:10.1207/S15326985EP3801_3) | Worked diagram first; completion diagram (blanked labels/edges) next |
| Expertise reversal | Kalyuga et al. 2003 (doi:10.1207/S15326985EP3801_4); Kalyuga 2007 (already cited in ADR-0041) | Fade the diagram for `mastered` concepts; never force a diagram on a known concept |
| Concept maps | Schroeder et al. 2018: g = 0.58 overall (142 effects, n = 11,814); **constructing g = 0.72 vs studying g = 0.43** (doi:10.1007/s10648-017-9403-9); Ponce, Mayer & Méndez 2025: learner-generated graphic organisers g+ = 0.59 memory, 0.63 comprehension (secondary) | Prefer **learner-constructed** maps to shown maps at thinking moments |
| Learner-generated drawing | Fiorella & Mayer 2016: drawing beat controls in 26 of 28 studies, median d = 0.40 (doi:10.1007/s10648-015-9348-9); a meta-analysis reports g = 0.69 overall, 0.85 factual, 0.44 inferential, **0.22 transfer** (secondary; year unconfirmed); Fiorella & Zhang 2018: benefit depends on guidance (secondary); 2025 EPR meta-analysis of supported vs unsupported drawing, 14 studies / 16 comparisons, mixed (doi:10.1007/s10648-025-10067-7, abstract only); a 2023 meta-analysis: prior knowledge moderates transfer (doi:10.1007/s10212-023-00754-w, secondary) | Give **partial support** (node palette given, the learner draws edges), not a blank canvas, for novices; expect smaller effects on transfer than on recall |
| Self-explanation with diagrams | Ainsworth & Loizou 2003: diagram learners self-explained more and learned more than text learners (doi:10.1207/s15516709cog2704_5; not re-fetched); Ainsworth 2006 DeFT: multiple representations carry translation costs (doi:10.1016/j.learninstruc.2006.03.001) | One representation per moment; ask "explain this arrow" as the tutor's question, not a second diagram |
| Feedback addresses the task | Kluger & DeNisi 1996 (already in ADR-0041) | Diagram critique lists missing/extra/reversed edges, never the person; state colours read "not checked yet / in progress / checked", no red for `gap` (*chosen*) |

Caution: the effects above come from classroom and lab studies on mostly novice learners, with outcomes measured
minutes to weeks later. reader-ai has one adult professional learner on a technical book. None of these sizes may be
assumed for the owner; section 8 measures.

## 4. The vertical: what visual helps at each level

| Level | Visual | Data (all exists or is specified) | Model calls | Adaptation by ADR-0041 state |
| --- | --- | --- | --- | --- |
| **Hub** (R1) | Concept map: the `requires` DAG across courses, nodes coloured by state, size by number of lessons teaching it | SRV-KB `view(...).requires`, L5 state = f(`learner_events`) | 0 | Collapse `mastered` subtrees; expand the frontier: concepts whose `requires` are all `mastered` but which are themselves `new`/`learning` ("what you can learn next") |
| **Course** | Route map: G1 lessons in order, each with its `teaches` concepts; inserted review sessions from `learner_routes`; today's position | `course_plans`, `lessons.teaches`, `learner_routes` | 0 | Review sessions drawn where the route inserted them, with the statement id as their reason (ADR-0041 Decision 6) |
| **Lesson** | Prerequisite strip: the lesson's `teaches` and the concepts they require, coloured by state; then one diagram per thinking moment | `teaches`, `requires` | 0 | A `gap` prerequisite is shown first, linked to its review items |
| **Thinking moment** | Worked diagram / completion diagram / draw-it canvas; the tutor critiques a drawing by graph diff | `diagram/v1` attached to a `diagnostic`/`check` item, a `lab`, a `tradeoff` or an `explain` cell | 0 at study time (compile time: section 5) | `new` → worked; `learning` → completion; `gap` → redraw in review session; `mastered` → none, or optional "draw from memory" as retrieval |

**What a thinking moment is** (proposed definition): a point in the ADR-0041 workflow where the learner must produce
something — a pretest item (start), a `tradeoff` cell (explain), a lab (practice), a check item (check) — plus any tutor
question asked on a cell (`tutor_questions` per cell is the signal of where the learner gets stuck).

Hub and course maps are read-only, generated graphs. They do not need Excalidraw: a React-rendered inline SVG (DOM
elements, not a blob) is lighter, accessible with real `<title>`/ARIA and testable. **Recommendation: Excalidraw for
the lesson and thinking-moment level, where the learner draws; native SVG for hub and course maps** (the owner may
prefer one look everywhere; open question 1).

## 5. Design options

### 5.1 The common core: `diagram/v1`

A small JSON spec, validated by a JSON Schema like `cell.schema.json`:

```yaml
diagram:
  id: dia:l02-hd-1                 # stable within the lesson revision
  layout: flow-lr | tree | layers | cycle | sequence
  role: worked | completion | draw  # draw: nodes given, edges hidden
  nodes:  [{id: n1, label: "≤ 60 chars", concept: con:…?, cite: spn:…?}]   # ≤ 12
  edges:  [{from: n1, to: n2, rel: requires | causes | part_of | produces | flows_to | contrasts,
            label: "≤ 40 chars"?, cite: spn:…?}]                           # ≤ 16
  blank: [n3, e2]                  # completion role: which labels/edges are hidden
```

- **Rendered by code**: `diagram/v1` → layout (own layered layout for ≤ 12 nodes, or `diagram/v1` → Mermaid flowchart
  text → mermaid-to-excalidraw; the spike picks) → `convertToExcalidrawElements(…, {regenerateIds: false})` with
  `customData` provenance, `roughness` 0–1 (Calm), `locked` for worked diagrams.
- **Text equivalent by code**: "n1 → requires → n2" lines in the course language; serves accessibility, the
  adversarial reviewer (who reads text), the notebook fallback, and the grader.
- **Notebook compatibility (ADR-0004)**: the spec lives in cell metadata under `reader`; a Mermaid code block with the
  same graph goes in the cell source, so the `.ipynb` stays readable in Jupyter/VS Code (hypothesis: JupyterLab ≥ 4.1
  renders Mermaid in Markdown; not re-fetched).

### 5.2 Options

| | (a) Compile-time diagrams | (b) Tutor emits a diagram at answer time | (c) Learner sketches, code reads the scene | (d) Hybrid: (a) + (c), (b) later |
| --- | --- | --- | --- | --- |
| What | The drafter adds `diagram/v1` to thinking moments; verified with the lesson; approved at G2 | The tutor's answer JSON gains an optional `diagram/v1` built from the sent spans | Excalidraw canvas at a thinking moment; the scene is reduced to (labels, edges) and compared with the reference graph | (a) supplies reference graphs; (c) uses them; (b) only after (a) and (c) measure |
| Verification | **Strong.** Rules (code): schema, caps, every node a `teaches`/registry concept or cited span, every edge with `rel` ≠ `requires` cites a span, no orphan nodes, DAG where `layout` implies one. Fact-check (existing stage): each edge becomes a templated claim "A *rel* B" with its citation, one verdict per claim. Adversarial review reads the text equivalent. G2: the owner sees the rendered diagram | **Medium.** Code checks every node/edge cites a span alias that was sent (as INV-TUTOR-2 does for citations); no fact-check pass at answer time | **Deterministic grading** of structure: matched nodes via SRV-KB `resolve` (exact id or alias), edges present / missing / reversed / extra. Free text and unbound arrows are reported, not graded | Strong where it matters (reference graphs are G2-approved) |
| Cost | Draft output + ~700 tokens per diagram (hypothesis); 3 diagrams ≈ +12% of the 17.6k-token draft output, so ≈ +$0.04–0.07 per draft pass if cost scales with output (hypothesis); plus fact-check verdicts per edge. Must be measured (`diagram-cost`) against the $8 cap | Diagram ≈ 300–800 output tokens vs 92–310 today: tutor output roughly 2–4× (hypothesis); output cap in SRV-TUTOR must rise; per-question cost increase unmeasured | $0 (code) | (a) + $0 |
| Latency | None at study time | Adds to the 3 s p95 first-token budget only if streamed first; render after the answer | Instant | None |
| Security | Model output → validated JSON → elements; labels are text, `link` never set | Same, plus prompt-injection surface from spans: the schema has no URL/markup field, so injection can only produce wrong labels, caught by citation check (not by truth) | The learner's own scene: validator strips `link`, rejects `image`/`embeddable`/`iframe`, caps size; stored as learner data (ADR-0017), never in spans or logs | As (a)+(c) |
| ADR fit | ADR-0009/0039 pipeline: no new stage, more claims; ADR-0004 metadata; ADR-0013 matrix gains Excalidraw (new ADR) | SRV-TUTOR's "no image" rule and answer schema change; ADR-0039 B8 unaffected (owner's own provider) | ADR-0041: a structural answer type is new (section 6) | Section 6 |
| Main risk | Diagrams that are true but useless (cited, yet not the relation the question needs) — only G2 and the spike catch it | Unverified-at-truth diagrams shown mid-confusion | Learner time: drawing costs minutes from a 60-minute day (ADR-0010); alias matching misses synonyms | Scope |

**Why not let a model read the drawing?** SketchJudge (above) shows multimodal models lag humans on hand-drawn
diagrams, and ADR-0041 forbids "a model deciding mastery". Scene JSON gives structure for free, so the grader is
code. A model may later *phrase* the critique from the code's diff (ADR-0041 B3 pattern, deferred), never decide it.

### 5.3 Accessibility

Excalidraw draws on `<canvas>`; canvas content is not in the accessibility tree unless the app mirrors it (Figma had
to add synthetic DOM nodes: [Figma blog](https://www.figma.com/blog/building-accessibility-into-a-canvas-based-product/)).
Requirements (proposed): every diagram has the generated text equivalent (collapsed by default, section 3
redundancy); every draw-it moment has an equivalent **keyboard form**: pick "A — relation — B" from the given nodes,
producing the same graph the canvas would, graded by the same code. Colour is never the only carrier of state
(shape/label too); contrast per Calm (4.5:1 text, 3:1 graphics). `prefers-reduced-motion`: no draw-on animation.

### 5.4 Events and ADR-0041

ADR-0041's rules must not break: only counted machine-graded check answers move state; `detail` is never
model-written; no learner event in spans or logs; no client-supplied order or time read by a rule.

- **Within ADR-0041 as accepted (slice):** a draw-it moment is a check item with `answer: {type: self}`. The learner
  draws, then sees the reference and rates themselves; the event is `kind: answer` with the drawn graph (labels,
  edges, counts of unbound arrows) in `detail`. Self-graded answers feed FSRS only (Decision 3), so the canvas
  changes no concept state. The code's diff is shown as feedback but not recorded as an outcome.
- **Needs a new proposed ADR (amending ADR-0041, ADR-0013, ADR-0004):**
  1. a machine-graded `answer.type: graph` (given nodes, expected edge set, a rule for partial credit, e.g. correct
     iff all expected edges present and none reversed — *to be chosen*), so a drawing can count toward `mastered`;
  2. event kinds `diagram_shown` and `diagram_drawn` (or one `diagram` kind with a `detail.action`), **read by no
     rule**, like time today — needed to measure exposure in the spike;
  3. diagram role chosen by concept state (worked/completion/draw/none) as a third kind of adaptation beside the two
     route actions; it writes no revision (all roles are views of one G2-approved spec) and is suspended while a
     concept is `disputed`, like route actions;
  4. ADR-0013's matrix: Excalidraw for lesson diagrams and learner canvases; Mermaid stays as the notebook fallback.

Re-check budget: learner-rules part 1 found the cap of 5 re-checks saturated on 96% of study days. Draw-it moments in
review sessions must not take re-check slots; they belong to the review session's 10-item budget (Decision 6), which
the new ADR should state.

## 6. Recommendation

1. **Adopt (d), staged.** Reference diagrams are compile-time, verified like any claim; learners draw at thinking
   moments; code grades structure; the tutor emits diagrams only after (a) and (c) show value and a tutor-cost spike
   runs.
2. **The model never writes Excalidraw elements or coordinates.** It writes `diagram/v1`; code validates, lays out,
   converts, and generates the text equivalent. This removes the render-but-wrong failure class that
   DIAGRAM-FAIL-BENCH and the Excalidraw+ layout checks point at, and keeps one verification path (per-edge claims
   through fact-check).
3. **Adapt by concept state as a view, not as content**: worked → completion → draw → none, keyed by ADR-0041 state,
   behind a new proposed ADR (section 5.4); until it is accepted, show worked diagrams to everyone and offer draw-it
   as self-graded.
4. **Native SVG for hub and course maps**, Excalidraw (lazy-loaded, view mode for worked diagrams, edit mode for
   draw-it) at the lesson level.
5. **Pin Excalidraw 0.18.1 exactly**, self-host fonts, hide every UI action that reaches a network endpoint, validate
   every scene (no `link`, `image`, `embeddable`, `iframe`; size cap), never create an SVG blob; prove all of it under
   the unchanged app CSP before any spec is approved.

## 7. First slice and pre-registered spikes

### 7.1 Slice S1 ($0 model cost)

| Step | Output | Gate |
| --- | --- | --- |
| 1. Spike `excalidraw-csp` ($0) | Storybook story + Playwright run of `<Excalidraw viewModeEnabled>` and an editable canvas under the **exact** `localhost` CSP from `deploy/Caddyfile`, fonts self-hosted, network logged | Pass iff: 0 CSP violations during load, draw, view mode and `exportToBlob` (PNG); 0 requests to non-self origins; WEB-UI INV-UI-4 still green; Vite lesson-route gzip delta reported (no threshold — owner decides); also report whether `exportToSvg` and font inlining violate CSP (expected: `style-src-attr`, `new Function`) |
| 2. `diagram/v1` schema + pure converter (web) | `diagram/v1` → skeleton → elements; → text equivalent; scene → graph reducer; scene validator | Property tests: converter output always validates; reducer(converter(spec)) recovers spec's edges; validator rejects `link`, `image`, `embeddable`, `iframe`, oversize |
| 3. "Draw the dependencies" moment per lesson | From the lesson's `teaches` and their G2-approved `requires` edges (SRV-KB): nodes given, edges hidden; the learner connects them on the canvas or with the keyboard form; self-graded `answer` event with the drawn graph in `detail`; diff shown | Uses only approved data; no model call; no ADR-0041 change |
| 4. Lesson prerequisite strip | Native SVG of `teaches` + `requires`, coloured by state | After SRV-LEARNER exists; static colours before |

Specs touched (each needs its own approval per H1): a new WEB-DIAGRAM spec; SRV-LESSON `cell.schema.json`
(`reader.diagram` metadata) — a schema change with H2 consequences for VEC-LESSON-1; WEB-NOTEBOOK (renderer). CSP and
rendering are security-adjacent: `deep-reviewer` approval before approval of the spec (AGENTS.md "Complex work").

### 7.2 Spike `diagram-cost` (before slice S2: compile-time worked diagrams)

Like `prerequisites-cost` (ADR-0041 Consequences): two runs on L02 of the drafter prompt asking for ≤ 3 `diagram/v1`
specs on thinking moments, plus fact-check of the edge claims. Report: first-try rule pass rate per diagram, share of
edge claims `supported` / `unsupported` / `contradicted`, added output tokens and dollars per pass, and whether the
lesson's total stays ≤ $8 under ADR-0041's formula. Pass iff the total stays ≤ $8 and ≥ 80% of edge claims are
`supported` on both runs (*chosen*, hypothesis). Owner rates each diagram at G2: "helps / neutral / misleading".

### 7.3 Spike `visual-moments` (does it help the learner?), pre-registered

- **Design.** One learner (the owner), within-learner, randomised by concept. For each lesson, the `teaches`
  concepts are split by a seeded hash into arm D (the diagram role the policy picks: worked/completion/draw) and arm
  T (text only, same cells). Seed and assignment committed before the first session.
- **Primary outcome.** Delayed retrieval: correctness of the first counted re-check on the concept ≥ 1 day after its
  lesson (ADR-0041 re-checks), arm D vs arm T. Machine-graded check items only.
- **Secondary.** First-exposure check correctness; `gap` flags per concept; time to first correct (reported only);
  tutor questions per cell; self-graded draw-it agreement with the code's diff.
- **Size.** 23 lessons × ~8 concepts ≈ 184 concepts, ≈ 92 per arm. With baseline 0.70 and a true +0.15, a two-sided
  two-proportion test at α = 0.05 has power ≈ 0.70 (computed here; normal approximation, independence assumed —
  concepts within a lesson are correlated, so effective power is lower). The censoring found by learner-rules (re-check
  cap saturated) reduces usable re-checks; report the uncensored n per arm.
- **Decision rule.** Keep the diagram policy iff the arm-D minus arm-T difference in primary outcome is ≥ +0.10 with a
  90% Wilson/Newcombe interval excluding 0, on n ≥ 60 uncensored re-checks per arm; otherwise report "not shown", keep
  draw-it as optional, and do not proceed to tutor-time diagrams. n = 1 learner: no claim generalises beyond the owner.
- **Cost.** $0 at study time; compile-time diagrams as measured by `diagram-cost`.

### 7.4 Fields needed from the owner's lessons dataset

Per lesson revision: lesson id, revision sha256, course id, language, G1 order; `teaches` (con ids); cells with id,
kind, workflow step; pretest/check items with id, concept, answer type and key (keys, not book text); citation span
ids per cell (ids only, no text); `tradeoff` and `lab` cell ids; the concepts' `requires` edges with registry version;
existing Mermaid/figure references in the source (page and span id only) if the ingest captured figures.

Per learner (once stage 6 runs): `learner_events` rows (id, seq, recorded_at, session, lesson, revision, cell, item,
concepts, kind, outcome, attempt, a `served_as` marker for first exposure vs re-check vs dispute — already proposed in
`docs/progress.yaml` V.spike.learner-rules `next`), concept state transitions with rules_version, `learner_routes`
rows, `tutor_questions` per cell (counts and times, not text).

New for the spike: diagram id, role shown, arm, shown/opened timestamps (server time), drawn graph (labels, edges,
unbound-arrow count), self-rating, code diff (missing/reversed/extra edge counts).

For `diagram-cost`: the per-stage cost ledger rows and the fact-check verdict per edge claim.

## 8. Risks

- **Package churn.** The skeleton API is beta; the stable line (0.18.1, April 2026) lags daily `next` builds. Pin, and
  wrap behind our converter so a change touches one file.
- **CSP regressions.** The bundle contains code paths that would violate our CSP (`setAttribute("style")`,
  `new Function`); they must stay off the paths we use. A Playwright CSP-violation check belongs in the stage live
  check.
- **Time.** Drawing costs minutes; the 60-minute day (ADR-0010) and the review session's 10-item budget bound it.
- **Alias matching** (SRV-KB `resolve`) will miss free-text labels a learner invents; the keyboard form and a node
  palette avoid free text in v1.
- **True but unhelpful diagrams** pass every check except G2 and the spike.

## 9. Open questions for the owner

1. One look everywhere (Excalidraw for hub and course maps too) or native SVG there and Excalidraw only in lessons?
   Hand-drawn (`roughness` 1–2) or clean (`roughness` 0) to fit Calm?
2. How many minutes per lesson may drawing take from the 60-minute day?
3. Accept writing a proposed ADR for: Excalidraw in ADR-0013's matrix, a machine-graded `graph` answer type, diagram
   events read by no rule, and state-based diagram roles (section 5.4)?
4. Tutor-time diagrams: wanted at all, given they raise per-question cost and are verified only for citation, not
   truth? Or only "show the lesson's reference diagram" from the tutor?
5. Is it acceptable that about half of each lesson's concepts get no diagram for the duration of `visual-moments`
   (needed to know whether diagrams help you)?
6. Should learner drawings be shareable with a study partner (ADR-0016) or stay private learner data?

## Sources

Package and tools (read 2026-12-04): npm registry entries for `@excalidraw/excalidraw` and
`@excalidraw/mermaid-to-excalidraw`; the 0.18.1 tarball (`npm pack`, inspected in a scratch directory, not installed);
[installation](https://plus.excalidraw.com/docs/sdk/excalidraw/installation),
[skeleton API](https://plus.excalidraw.com/docs/sdk/excalidraw/api/excalidraw-element-skeleton),
[export utils](https://plus.excalidraw.com/docs/sdk/excalidraw/api/utils/export),
[mermaid-to-excalidraw](https://github.com/excalidraw/mermaid-to-excalidraw),
[excalidraw-mcp](https://github.com/excalidraw/excalidraw-mcp) (README and `src/server.ts`),
[Excalidraw+ MCP](https://plus.excalidraw.com/docs/mcp),
[tldraw license key](https://tldraw.dev/sdk-features/license-key),
[tldraw accessibility](https://tldraw.dev/sdk-features/accessibility),
[Figma canvas accessibility](https://www.figma.com/blog/building-accessibility-into-a-canvas-based-product/).

Model reliability: [DIAGRAM-FAIL-BENCH](https://neurips.cc/virtual/2026/173008);
[MermaidSeqBench, arXiv 2511.14967](https://arxiv.org/abs/2511.14967);
[SketchJudge, arXiv 2601.06944](https://arxiv.org/abs/2601.06944).

Learning science (DOIs in section 3): Clark & Paivio 1991; Larkin & Simon 1987; Mayer 2021; Noetel et al. 2022;
Ginns 2006 (via Beege et al. 2019); Schroeder & Cenkci (spatial contiguity); Schneider et al. 2018; Alpizar et al.
2020; Rey 2012; Butcher 2006; Adesope & Nesbit 2012; Sweller & Cooper 1985; Renkl & Atkinson 2003; Kalyuga et al. 2003;
Kalyuga 2007; Schroeder, Nesbit, Anguiano & Adesope 2018; Ponce, Mayer & Méndez 2025; Fiorella & Mayer 2016;
Fiorella & Zhang 2018; the 2025 EPR supported-drawing meta-analysis; Ainsworth & Loizou 2003; Ainsworth 2006;
Kluger & DeNisi 1996. Values marked "secondary" come from search summaries of the papers, and "not re-fetched" values
were not opened in this pass; re-check both before any of them enters a spec or ADR.

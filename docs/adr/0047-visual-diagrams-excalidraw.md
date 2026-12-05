---
id: ADR-0047
title: Visual diagrams — Excalidraw 0.18.1 patched at build time for lesson diagrams and learner canvases (CSP unchanged, Mermaid the notebook fallback), `diagram/v1` written by the model and drawn by code, a machine-graded `graph` answer type, diagram events read by no rule, diagram roles by concept state as a view (amends ADR-0004, ADR-0005, ADR-0009, ADR-0013, ADR-0039, ADR-0041)
status: proposed
date: 2026-12-05
verified_by: "proposed: WEB-DIAGRAM tests — the build plugin fails the build closed on another version, another sha256, an altered anchor, a missing row, a module outside the pinned dist/prod/ and an esm.sh or CSS data: URL in the output; under the production CSP the built app and the built Storybook raise 0 securitypolicyviolation events and make 0 requests to another origin while a lesson diagram is viewed, completed and drawn and while paste, drop and blocked shortcuts are tried (WEB-UI INV-UI-4 extended); validateScene refuses link, image, embeddable, iframe, magicframe, frame, files and oversize scenes at every entry and exit; SRV-LEARNER vectors for `graph` grading (shared with WEB-DIAGRAM) and for the role function; a property test that replaying a log with and without diagram_shown and diagram_drawn rows gives the same concept state, statements and routes; a test that graph items never enter the re-check or dispute pool; SRV-PIPELINE property tests that the Mermaid fallback has exactly one fence and parses back to its diagram's graph; trace-check green"
revisit_when: "proposed: a CSP violation or a request to another origin is found in the built app on a diagram path; an Excalidraw upgrade is needed (a security advisory against 0.18.1 or a fix the integration needs) and the spike harness does not pass under the new patch table; the visual-moments spike reports 'not shown'; or learner-rules reports, at a checkpoint (ADR-0043 Decision 1), first-attempt accuracy on graph items more than 0.15 (chosen) below that on the other machine-graded check items of the same concepts"
supersedes: []
amends: [ADR-0004, ADR-0005, ADR-0009, ADR-0013, ADR-0039, ADR-0041]
---

## Context

The owner (2026-12-04, paraphrased from Russian): a convenient API to Excalidraw, so that the right diagram is in front of the learner at the questions and patterns where they have to think, with visualisation and adaptation to the learner. [docs/research/visual-learning-excalidraw-2026-12.md](../research/visual-learning-excalidraw-2026-12.md) (the *visual note*) checked the idea against the repository, the package and the literature; its section 5.4 lists four decisions that need a proposed ADR, and its open question 3 asks the owner for one.

Evidence the note relies on (its section 3; DOIs there):
- Constructing concept maps beats studying them: g = 0.72 against 0.43 (Schroeder et al. 2018). Learner drawing beats controls in 26 of 28 studies, median d = 0.40 (Fiorella & Mayer 2016), with smaller effects on transfer.
- Worked examples, then fading (Renkl & Atkinson 2003); expertise reversal (Kalyuga et al. 2003).
- Models read hand-drawn diagrams poorly (SketchJudge, 1,015 drawings: "even advanced MLLMs lag significantly behind humans") and generate diagrams that "may render while violating task-critical structural constraints" (DIAGRAM-FAIL-BENCH). Scene JSON gives the drawn graph without vision.

None of these effect sizes is a measurement of the owner (note section 3, caution).

**The CSP spikes** (`spikes/excalidraw-csp/RESULT.md`, $0, each pre-registered and reviewed by deep-reviewer):
- **Unpatched, run 3: FAIL** on the zero-violation rule under the app's exact CSP (`deploy/Caddyfile`, site `localhost`: no `data:`, no `'unsafe-inline'`, no `'unsafe-eval'`, no frames, `connect-src 'self' wss://localhost`). Four findings:
  - F1: 230 of Excalidraw's 232 font faces carry a hard-coded `https://esm.sh` fallback; 230 blocked requests and about 234 violations per mount, 0 responses;
  - F2: 4 `data:` SVG images at module load;
  - F3: `data:` PNG cursors while editing;
  - F4: "Add to library" in the selection context menu.
- **The owner's choice** (2026-12-04, in the session), of four options (patch the package, add `data:` to `img-src`, accept and document the violations, another canvas): «пропатчить пакет при сборке», patch the package at build time; the CSP stays as it is.
- **Patched build, run 1: PASS** on the rule pre-registered for it, on the first run, in the production build:
  - P1: 0 enforced violations, 0 endpoint reports and 0 CSP console lines in all 5 gated scenarios (run 3: 234–237 events each);
  - P2: 0 requests to another origin in all 8 Excalidraw scenarios;
  - P4: render, drawing, labelling read back from the scene, and PNG export (26,223 B) intact;
  - P7: the manifest is complete with the pinned sha256, and the patch's unit tests show it throws on a changed sha256, an altered anchor of every row, a missing row, a `?query` id, a `dist/dev/` id and a second package root.
  - Not part of the rule and not reproducible from the repository (a scratch config): four full builds with one tamper each exited 1 on a changed anchor, a changed sha256 and the `development` condition. The `development` build stopped at the row check, so the module-graph walk has fired only in the unit tests.
- **The patch** is a Vite plugin (`spikes/excalidraw-csp/patch/excalidraw-patch.ts`, build only, `load` hook). It applies 9 rows, declared as data, to 3 files of `dist/prod/` pinned by sha256: it drops the esm.sh fallback, turns 4 module `data:` images and 7 CSS `data:` URLs into 7 emitted same-origin assets (3,027 B), replaces three cursors with CSS `crosshair` or nothing, and removes "Add to library" and "Copy to clipboard as SVG" from the context menus.
- **What the patch does not do** (measured):
  - a hostile scene still keeps a `link` and renders an `iframe` element as a sandboxed `srcdoc` frame, so a scene validator is the only line against those elements;
  - `exportToSvg` still raises 9 `style-src-attr` violations and 1 `unsafe-eval` violation;
  - `vite dev`, Storybook dev and Vitest stay unpatched.
- **Not exercised by the harness:** paste, drag-and-drop, import, the laser and image tools by shortcut, the library sidebar by keyboard (RESULT.md, "What PASS means here").
- **Open after the patch** (the result reviewer's probe, not the harness): `f` creates a frame (a hidden tool answers its shortcut); the hidden library trigger keeps keyboard focus; Cmd+K adds a link to another origin inside a session; view mode keeps its menus.
- **Bundle**, gzip level 9: lazy JS 358,747 B, its CSS 21,724 B; 83 dynamic chunks, 1,358,000 B, load only when used.

**Constraints already decided:**
- ADR-0013's rendering matrix lists Mermaid (`securityLevel: strict`) for diagrams. WEB-RENDER defers Mermaid to stage 4b and never creates an SVG blob: a top-level SVG blob URL runs script in the app origin.
- ADR-0009: every claim cites a span; fact-check gives one verdict per claim; G2 sees a deterministic function of the last model-written revision (SRV-PIPELINE FR-PIPELINE-8 (d)).
- ADR-0041 (accepted): only counted, machine-graded, first-attempt `check` answers move concept state; no model decides mastery; `detail` is never model-written; adaptation is route-only (C1); route actions are suspended while a concept is `disputed`; `requires` edges are approved at G2, not fact-checked in v1. Review sessions hold at most 10 items, counted at 1 minute each, shortened to the minutes left with at least 1 item; re-checks are capped at 5 a session.
- ADR-0043 (accepted): a review session is its own session; every session serves its due re-checks first, then review items; `served_as` is set by the server; reports are split where an item property confounds them (its Decisions 2 and 5).
- ADR-0044 (accepted): runtime moves select G2-approved items and write `serve` rows. Its Decision 3 lists "diagram role by state" as not catalogued, waiting for this ADR. Its Decision 8 expects the notebook-stage output cap (32,000 tokens) to truncate revise at about 4 taught concepts once ADR-0041's items and A1 are in.
- spikes/learner-rules part 1: the re-check cap of 5 is hit on 96% of simulated study days.
- ADR-0039 B8: `personal-use` source text never leaves the host by an unlisted path.
- ADR-0045: nothing is shared with another person, so learner drawings stay private learner data (the visual note's open question 6 is moot).

## Options

| Question | Option | Gives | Costs (numbers) |
| --- | --- | --- | --- |
| Canvas under the CSP | **V1. Excalidraw 0.18.1, pinned, patched at build time by a fail-closed plugin** (the owner's choice) | 0 violations and 0 other-origin requests measured; CSP unchanged; MIT | A 9-row patch table tied to 3 sha256 pins; every upgrade is a new table and a re-run of the harness; dev and test builds stay unpatched |
| | V2. Add `data:` to `img-src` | No patch for F2, F3 | Changes the app CSP for every page; F1 (230 blocked font requests) and F4 remain |
| | V3. Accept and document the violations | No code | About 234 violations and 468 console lines per mount; WEB-UI INV-UI-4 cannot hold |
| | V4. Another canvas (tldraw) | Better canvas accessibility | A licence key off loopback, or rendering stops after 5 s (visual note 2.7) |
| | V5. Mermaid only | Already in ADR-0013 | No learner canvas, so the drawing effect (d = 0.40) is out of reach |
| Who draws | **D1. The model writes `diagram/v1`; code validates, lays out, converts and writes the text equivalent** | One verification path (per-edge claims); no render-but-wrong class | A converter and a layout to maintain |
| | D2. The model writes Excalidraw elements | No converter | Coordinates and raw elements unchecked; the class DIAGRAM-FAIL-BENCH reports |
| Grading a drawing | **G1. A machine-graded `graph` answer: the drawn edge set against a key derived from a verified diagram** | Counts toward state like any check item; replayable; 0 model calls | Free-text labels are not graded; a harder item type in the counted stream |
| | G2. Self-graded only (`answer: {type: self}`) | Inside ADR-0041 as accepted | A drawing never moves state |
| | G3. A model reads the drawing | Reads free form | A model deciding mastery (ADR-0041 A3 rejected); SketchJudge |
| Adaptation | **A1. The role (worked, completion, draw, none) is a pure view of concept state** | No content regenerated (C1); 0 cost | One more policy table in `rules.yaml` |
| | A2. Per-learner diagram variants written by a model | Fitted diagrams | ADR-0041 C2's cost and one G2 review per variant |
| | A3. One view for everyone | Least code | Ignores expertise reversal |

## Decision

V1, D1, G1, A1. Every number marked *chosen* is an initial policy value (ADR-0039 A5) and a hypothesis.

**1. Excalidraw renders lesson diagrams and learner canvases.**
- **Pin.** `@excalidraw/excalidraw` is pinned to exactly **0.18.1** in `web/package.json` and the lockfile.
- **Build-time patch.** The production build of `web/` applies a build-time Vite plugin carrying the spike's patch table: the same 9 rows, the same 3 sha256 pins and the same fail-closed checks. The checks are the version, the sha256 of each target, an exact match count per edit, every row applied, a module-graph walk that admits only the pinned root's `dist/prod/`, each target loaded once per build, and an output scan for `esm.sh` and CSS `data:` URLs. Any mismatch fails the build. No patched file is committed; the plugin rewrites the package's bytes as the bundler loads them.
- **Storybook.** Its build (`npm run build-storybook`) applies the same plugin. `vite dev`, Storybook dev and Vitest stay unpatched and may log the run-3 violations. Every CSP assertion therefore runs against built output only.
- **Upgrades.** An upgrade of Excalidraw is a new patch table and a re-run of the spike harness, or its successor in `e2e/`, under the unchanged CSP. The pin moves only on PASS. A failed re-run keeps 0.18.1 and goes to the owner.
- **The CSP stays as it is.** No `data:`, no `'unsafe-inline'`, no `'unsafe-eval'`, no frame source. A change that needs one is a new ADR.
- **What the integration never does:** call `exportToSvg` or create an SVG blob (WEB-RENDER), mount the collaboration, share-link, library, text-to-diagram or embed UI, or reach any host other than the app's origin.
- **Accepting a scene.** Every scene the app accepts or emits passes a validator, `validateScene`. It refuses `link` on any element; the `image`, `embeddable`, `iframe`, `magicframe` and `frame` element types (`frame` is harmless but belongs to a hidden tool); a font family other than the one the canvas uses; a non-empty `files` map; and oversize scenes. It runs on every scene served to the component and before any scene is stored. Under this CSP it is the only line against `iframe` elements (measured).
- **Paste, drop and shortcuts.** The harness never exercised them, so the integration does not rely on the package's own handlers:
  - while a canvas is mounted, `paste`, `drop` and file `dragover` events are stopped in the capture phase before the package sees them, unless their target is one of the app's own editable fields outside every canvas;
  - keyboard shortcuts on the canvas pass through an **allow-list** of the keys its views need; every other combination is cancelled, which covers open, save, export, link, help and every hidden tool;
  - inside a session, a change that adds a link or a refused element is undone at once by a guard on the canvas's change handler.
- **Scope.** Lesson diagrams (Decision 2) and learner canvases (Decisions 3 and 5). Hub and course maps are not decided here (open question 5).
- **Loading.** The canvas loads lazily, only on a lesson that has a diagram. Fonts are served from a path under `/assets/`, where a miss is a 404, never the SPA's `index.html` (the Caddyfile already serves `/assets/*` as files only).
- **Mermaid stays.** ADR-0013's Mermaid renderer stays for Mermaid blocks in lesson markdown, and Mermaid is the notebook fallback (Decision 2), so the `.ipynb` stays readable in Jupyter and VS Code (ADR-0004).
- **Fallback.** When the canvas chunk fails to load, the app shows the diagram's text equivalent.

**2. `diagram/v1`: the model never draws.**

*The spec.* A diagram is a small JSON object, validated by a JSON Schema in SRV-LESSON:
- `id` (`dia:…`, unique in the revision); `layout` ∈ {`flow-lr`, `tree`, `layers`, `cycle`, `sequence`}; `concept`, the one `con:` id the diagram is about, or none;
- `nodes`: 2–12 (*chosen*), each `{id, label, concept?, cite?}`;
- `edges`: 1–16 (*chosen*), each `{id, from, to, rel, label?, cite?}`, with `rel` ∈ {`requires`, `causes`, `part_of`, `produces`, `flows_to`, `contrasts`};
- `blank`: the node and edge ids a completion view hides.

*Labels.* A label is one line: at most 60 characters for a node and 40 for an edge, with no control, zero-width or bidi characters and no backtick. The schema has no URL, markup or coordinate field. With those label rules and the escaping below, injected text can at most produce a wrong label.

*Where diagrams live.* The notebook metadata holds `reader.diagrams`, a list of specs (an ADR-0004 amendment). A cell shows one by naming its id in `reader.diagram`; a `graph` item names one in its answer (Decision 3).

*What code does with a spec:*
- turns it into Excalidraw elements: a layered layout, `convertToExcalidrawElements` with the spec's own ids, and provenance in `customData`;
- writes the text equivalent ("A → requires → B" lines in the course language);
- writes the Mermaid fallback at compile time, once, in SRV-PIPELINE:
  - it goes into the source of each non-`check` cell that shows the diagram, as one fenced block whose info string is `mermaid reader-diagram`;
  - each label is written quoted, with `"` and `#` as Mermaid's entity codes `#quot;` and `#35;`;
  - the block has exactly one fence and parses back to the spec's graph (a property test);
  - the app recognises the block by its info string and does not render it a second time;
  - a diagram shown only by `graph` items gets no fallback, so no key reaches the cell source, the tutor (FR-TUTOR-5) or a notebook reader.

*Where specs come from:*
- **The dependencies view, $0, outside the notebook.** At session open, code builds a diagram from the pinned revision's `teaches` and the `requires` edges approved in the registry at that moment, and shows it in the lesson header. Its id is `dia:deps`, and the registry version is recorded with it. It writes no revision and has no cell and no fallback. It is never a `graph` item, and its role is always worked.
- **Compile-time diagrams, written by the drafter into `reader.diagrams`.** They are content approved at G2 (ADR-0044's diagram slots, `proposed`), and they are verified like any claim (an ADR-0009 amendment):
  - an edge whose `rel` is not `requires` is a templated claim ("A *rel* B") with its citation, fact-checked with one verdict per claim;
  - a `requires` edge must join two nodes that name concepts, and it must be a registry edge: an approved one, or one the same compile's `prerequisites` stage proposes, approved in the same G2 batch (ADR-0041 Decision 4). G2 cannot approve a lesson whose diagram keeps an edge the owner rejected in that batch.
- **The gate for compile-time diagrams.** They, and so every `graph` item, are enabled only after a paid spike, `diagram-cost`, passes. Its rule is written here before it runs (ADR-0039 A6): two compiles of L02 with diagram slots, under the notebook-stage output cap in force. It passes iff, on both runs:
  - ADR-0041's cost formula (with every drafter change enabled at the time) is ≤ $8;
  - no notebook stage stops at `max_output_tokens`;
  - at least 80% (*chosen*, visual note 7.2) of the edge claims are `supported`.

  It reports the added output tokens per diagram, the first-try rule pass rate, and the owner's G2 rating of each diagram ("helps / neutral / misleading"). It is its own task, within `budget.live_runs_usd`.

**3. The `graph` answer type (amends ADR-0041 Decision 1).** A fifth answer type, machine-graded: `{type: graph, diagram, rel}`.
- **The key, derived by code.** `diagram` names a spec in the same revision's `reader.diagrams`. The given nodes are that diagram's nodes, and the key is the set of its edges whose `rel` is the item's `rel`, as ordered pairs (from, to), at least 1. `rel` is never `contrasts`, a symmetric relation. Verifying those edges (Decision 2) is the key's verification. The stem asks for exactly those relations ("draw every *requires* arrow between these concepts").
- **The item.** It is a `check` item and names exactly one concept, like every graded item.
- **Limits.** At most 1 per concept and 2 per lesson (*chosen*), inside the check cell's cap of 20. A lesson that teaches 10 concepts uses all 20 places for ADR-0041's 2 items per concept, so it has room for no `graph` item.
- **Before the attempt.** The UI hides the key and the diagram's edges, as it hides every key (ADR-0041 Decision 1). After the outcome it shows the reference diagram with the difference.
- **The response** is a set of ordered pairs of given node ids. The keyboard form ("A → B", the item's `rel` shown as the verb, chosen from the given nodes) produces the same set as the canvas. The canvas reads the scene this way:
  - a given node is the shape whose element id is that node's; a copy of it (a duplicate carries the same `customData`) is a new shape, not the node;
  - an arrow is an edge only if it is bound at both ends to given nodes and has exactly one arrowhead. An end arrowhead gives (start, end) and a start arrowhead gives (end, start). An arrow with both arrowheads or none is counted as undirected and is not an edge;
  - unbound or undirected arrows, free text and new shapes are not edges. The UI counts them and asks the learner to fix or remove them before submitting.

  The server deduplicates the pairs and refuses a pair that names an unknown node, a self-loop, or more than 32 pairs (*chosen*).
- **The grading rule** (*chosen*, open question 2). The server grades. With key K and response S:
  - **reversed** is the set of pairs (a, b) in K such that (a, b) is not in S and (b, a) is;
  - **missing** = |K ∖ S| − |reversed|, and **extra** = |S ∖ K| − |reversed|;
  - the outcome is `correct` iff S = K. An empty or absent response is `skipped`. There is no partial credit, because ADR-0041's outcomes are binary.
  - The server writes the three counts into `detail`, which no rule reads.
- **Counting.** A graph answer counts like any machine-graded `check` answer (ADR-0041 Decision 3: first attempt per item and session).
- **Outside the re-check and dispute pools** (amends ADR-0041 Decision 3). The re-check and dispute item of a concept is its least recently answered machine-graded check item that is not a `graph` item. Re-check slots are budgeted at 1 minute, and the cap of 5 is already saturated on 96% of simulated days.
- **The 2 required items.** ADR-0041's "at least 2 machine-graded check items per taught concept" counts non-graph items only, so every concept stays re-checkable.
- **A known confound, stated as ADR-0043 does.** Exact equality over up to 16 edges is probably harder than a choice item. With the error run at 2, two drawing slips on one concept give `gap`, and one resets a mastery streak. Every learner-rules report (ADR-0043 Decision 1) is therefore also split by `answer_type`, and this ADR's `revisit_when` watches the gap between graph and other items.

**4. Draw-it moments in review sessions (amends ADR-0041 Decision 6 (a)).** A gap concept's graph items join its review pool with its check and recall items (ADR-0043: `served_as = review`).
- **Budget.** They take places in the review session's **10-item budget**, never a re-check slot.
- **Minutes.** A session's minutes are the sum of its items' minutes: 3 for a graph item (*chosen*, open question 4) and 1 for any other item.
- **Where the cut happens.** At the same point as today: when the review route's items are written (SRV-LEARNER FR-LEARNER-13).
  - Items are taken in pool order. A graph item that does not fit in the minutes left is skipped, and the next item that fits is taken.
  - The guaranteed first item is the first non-graph item in pool order. One always exists, because every concept has at least 2 non-graph check items (Decision 3).
  - So "at least 1 item" and "never above `minutes_per_day`" both hold whenever 1 minute is free. With none free, the session is offered as optional, as ADR-0041 already provides.

**5. Diagram roles by concept state, a view (amends ADR-0041 Decision 6).** A diagram shown by a cell (not a graph item and not the dependencies view) is shown in one of four roles, chosen by a pure function of its `concept`'s state:

| State | Role | What the learner sees |
| --- | --- | --- |
| `new` | worked | The full diagram, locked |
| `learning` | completion | The diagram with `blank` labels and edges hidden; the learner fills them in, then sees the reference |
| `gap` | draw | The given nodes; the learner draws the edges, then sees the reference and the difference |
| `mastered` | none | A collapsed "Show diagram" control; opening it shows the worked view (expertise reversal) |
| `disputed`, or no learner state | worked | Role adaptation is suspended |

- **Policy.** The table is a policy value in `rules.yaml` (A5). A diagram with no `concept` is always worked.
- **When the role is fixed.** At session open, the server computes each role from the state replayed up to the session's `session_start` row and serves it with the pinned revision, so a role does not change inside a session. The server records the role, with the `rules_version` and `registry_version` it used, on the `diagram_shown` row (Decision 6).
- **What learners will see first.** A lesson's own `teaches` concepts are `new` in its first session, so they get the worked view there. Completion and draw appear when the lesson is revisited, and on diagrams about concepts taught earlier.
- **What a role is not.** A role is a view: it writes no revision, no `learner_routes` row and no `serve` row, and it is not a move. So it is not a `skills.yaml` row; this settles ADR-0044 Decision 3, row 8.
- **Not graded.** Completion and draw views of a cell diagram are not graded and never counted; only graph items are. A typed label is compared with the reference after trimming and Unicode NFC normalisation, for display only.
- **Before SRV-LEARNER exists,** every learner gets the worked role.

**6. Diagram events, read by no rule (amends ADR-0041 Decision 2).** Two kinds join `learner_events`:
- **`diagram_shown`.** The client posts it when a diagram's view is first displayed in a session, with the session, cell and diagram ids only. The server copies the learner, lesson, revision, cell and concept from the pinned revision, and sets `diagram_role`, `rules_version` and `registry_version` itself; the client never supplies them.
- **`diagram_drawn`.** The client posts it when the learner submits a completion or draw view: the edge pairs, read as for a graph answer, and the counts of unbound and undirected arrows and free text in `detail.client`. The server checks the node ids and writes the counts of missing, reversed and extra edges into `detail`.
- **One per session.** Each kind has a server-derived id from (learner, session, diagram, kind), written with insert-or-ignore, so it occurs at most once per diagram per session. Today SRV-LEARNER's event contract requires a client id; its revision makes the exception for these two kinds (Rework row 4).
- **Read by no rule.** Neither kind changes concept state, enters a statement's evidence or drives a route. Like time, they serve reports and the visual note's `visual-moments` spike, whose design needs its own pre-registration (this ADR does not decide it). Like every event, they keep a session from the idle end.
- **Privacy.** They follow ADR-0041's privacy, export and deletion rules unchanged: learner data, never in a span or a log.
- **No scene leaves the browser in v1.** Learner scenes are not stored on the server; the events carry the edge pairs only. A later change that stores scenes validates them on the server as well.

## Rejected options — why (numbers)

- **V2.** It changes the CSP for every page of the app to fix one component, and still leaves F1's 230 blocked font requests and F4.
- **V3.** About 234 violations per mount drown real signals: 468 console lines, so an assertion that the console is clean cannot pass (RESULT.md, run 3).
- **V4.** tldraw needs a licence key on a non-loopback HTTPS domain or stops rendering after 5 s; the VPS step would need a paid or watermarked licence.
- **V5.** Mermaid renders; it gives the learner no canvas, and constructing beats studying (g = 0.72 against 0.43).
- **D2.** Coordinates and raw elements cannot be checked against citations; the vendor's own MCP moved to semantic input with code-side layout checks (visual note 2.7).
- **G2 alone.** Drawing would never count; it stays available as the completion and draw views of Decision 5.
- **G3.** A model deciding mastery (ADR-0041 A3 rejected); models lag humans on hand-drawn diagrams (SketchJudge).
- **A2.** ADR-0041 C2: $1.39 to about $6.37 per regenerated lesson, plus one G2 review per variant.
- **A3.** Shows worked diagrams to learners who already know the structure (Kalyuga et al. 2003).

## Consequences

- **Easier.** A diagram is data a reviewer can read as text. A drawing is graded by code from scene JSON, and a new view is a row in `rules.yaml`.
- **Harder.**
  - The patch table is tied to three sha256 pins, so an upgrade is deliberate work: a new table plus the harness.
  - The canvas adds about 359 KB of gzipped JS and 22 KB of CSS to lessons that have a diagram, and about 86–99 KB of fonts per page.
  - Self-hosting means up to 234 woff2 files (13 MB) in the image, unless the families are restricted (WEB-DIAGRAM restricts them).
  - Compile-time diagrams add drafter output to a notebook stage that ADR-0044 already expects to truncate; `diagram-cost` measures it, and graph items wait for it.
- **The first slice** needs no model call: the dependencies view in the lesson header, worked for everyone until SRV-LEARNER serves roles. Graph items and cell diagrams arrive with `diagram-cost`.
- **Accessibility.**
  - The canvas is not in the accessibility tree. Every diagram has its text equivalent, collapsed by default, and every graph item and draw view has the keyboard form.
  - Colour never carries state alone, and there is no draw-on animation under `prefers-reduced-motion`.
- **Two experiments on one learner.** `visual-moments` and ADR-0044's A1 both randomise within lessons. They run one after the other, or factorially with independent salts (ADR-0044 Consequences).
- **ADR-0013's library rule is untouched.** "reader-ai never patches the package and never forks it" is about the owner's component library, `ui-builder-lib-with-agents`. Excalidraw is a third-party dependency patched only in the bundler, at a pinned version.
- **Forbidden, added to ADR-0041's list:**
  - a rule, statement or route that reads `diagram_shown` or `diagram_drawn`;
  - a client-supplied `diagram_role`;
  - a graph item as a re-check or dispute item;
  - a role that writes a revision, a `learner_routes` row or a `serve` row;
  - a model writing Excalidraw elements or coordinates, or grading a drawing;
  - a scene accepted or emitted without `validateScene`;
  - `exportToSvg`.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0013 | Rendering matrix, row "Diagrams" | Mermaid, `securityLevel: strict` | Lesson diagrams and learner canvases: Excalidraw 0.18.1, pinned, patched at build time by a fail-closed plugin, lazy, CSP unchanged, `validateScene` on every scene, paste and drop stopped, an allow-list of shortcuts, no `exportToSvg`. Mermaid blocks in markdown: Mermaid as before; Mermaid is also the notebook fallback | Decision 1; the owner's choice of 2026-12-04 |
| ADR-0004 | Cell kinds and metadata | Kinds and metadata as ADR-0041 and ADR-0044 left them | Notebook metadata `reader.diagrams` (`diagram/v1` specs); a cell names one in `reader.diagram`, with a code-written Mermaid fallback block (info string `mermaid reader-diagram`) in its source unless it is a `check` cell; check items may have `answer.type: graph` | Decisions 2, 3 |
| ADR-0009 | "Every claim cites a span"; the checks; G2 | Claims are `explain` claims and `changed`/`erratum` cells; G2 sees a deterministic function of the last model-written revision | Each diagram edge whose `rel` is not `requires` is also a claim, cited and fact-checked; a diagram's `requires` edge is a registry edge approved at G2, not a claim (ADR-0041 Decision 4); the rules stage checks diagrams and graph items; the Mermaid fallback is part of the deterministic function | Decision 2 |
| ADR-0005, ADR-0039 | Compile cost; notebook-stage output cap | As ADR-0041 and ADR-0044 left them | Plus compile-time diagrams, unmeasured until `diagram-cost`, whose rule is in Decision 2; the $8 cap is unchanged | Decision 2 |
| ADR-0041 | Decision 1, answer types | `choice`, `number`, `exact` (machine-graded), `self` | Plus `graph` (machine-graded, exact edge-set equality, key derived from a verified diagram); at most 1 per concept and 2 per lesson; inside the cap of 20; not counted toward the 2 required items per taught concept | Decision 3 |
| ADR-0041 | Decision 2, event kinds | `answer`, `recall_rating`, `lab_run`, `dispute`, `decline`, `session_start`, `session_end` (plus ADR-0043's `serve`) | Plus `diagram_shown` and `diagram_drawn`, server-derived ids, `diagram_role`, `rules_version` and `registry_version` set by the server; read by no rule | Decision 6 |
| ADR-0041 | Decision 3, re-checks and disputes | The concept's least recently answered machine-graded check item | The same, excluding `graph` items | Decision 3 |
| ADR-0041 | Decision 6, route adaptation | Two route actions (ADR-0044 adds runtime moves); review items counted at 1 minute, at least 1 item | Plus diagram roles, a view by concept state that writes nothing and is suspended while `disputed`; review sessions may serve graph items within the 10-item budget at 3 minutes each, the guaranteed item being a non-graph item | Decisions 4, 5 |
| ADR-0041 | Consequences, Forbidden | Its list, with ADR-0043's and ADR-0044's additions | Plus this ADR's seven items | Consequences |

ADR-0043 is not amended: splitting its reports by `answer_type` (Decision 3) is a reporting split under its Decision 1 and changes no value. Whatever the table does not name stays in force (A2). This ADR adds one pointer line each to ADR-0004, ADR-0005, ADR-0009, ADR-0013, ADR-0039 and ADR-0041 (A3).

## Rework (A8)

| Order | Artifact | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | WEB-DIAGRAM (new, `status: draft` in this change) | The build plugin and its tests (moved from the spike, with the result review's hardening), `diagram/v1` conversion, text equivalent, `validateScene`, `fromScene`, the lazy canvas with the hidden UI, the paste and drop stop, the shortcut allow-list, the link guard, the views of Decision 5, the keyboard form, the stories | 900–1,500 | none |
| 2 | WEB-UI | The exact pin; the plugin in the app and Storybook builds; INV-UI-4 also covers a lesson with a diagram in each view and a graph item; FR-UI-9's `data:` scan covers the patched chunks | 20–60 | INV-UI-4, FR-UI-9 |
| 3 | SRV-LESSON (with V.lesson-graded-cells) | `cell.schema.json`: `reader.diagrams`, `reader.diagram`, `answer.type: graph` with its bounds | 60–150 | VEC-LESSON-1 |
| 4 | SRV-LEARNER (draft, with ADR-0043 and ADR-0044) | `answer_type` `graph` and its grading (VEC-DIAGRAM-3 shared); pool exclusion; review minutes and the guaranteed item (FR-LEARNER-13); the role function and its `rules.yaml` table; the dependencies view; kinds `diagram_shown` and `diagram_drawn` with server-derived ids (an exception to the event contract's client id) and columns `diagram_role`, `rules_version`, `registry_version`; reports split by `answer_type` | 150–300 | none (draft) |
| 5 | SRV-PIPELINE (complex area; deep-reviewer approval) | Diagram slots in the drafter prompt; diagram rules (bounds, labels, ids, `requires` edges are registry edges between concept nodes, graph items' `diagram` and `rel`, no `contrasts`, 1 per concept and 2 per lesson, the 2 required items counted without graph items); edge claims to fact-check; the Mermaid fallback by code with its escaping and a parse-back property; G2 shows each diagram and refuses a rejected `requires` edge; `diagram-cost` first | 150–350 | FR-PIPELINE-3 (prompt inputs); FR-PIPELINE-4 (fact-report keys gain edge claims); FR-PIPELINE-8 (the deterministic F with the fallback; the G2 report); FR-PIPELINE-13 (task budgets); FR-PIPELINE-24 (rules); VEC-PIPELINE-7 (rule cases) |
| 6 | WEB-NOTEBOOK | The diagram slot in cells and the dependencies view in the lesson header; the graph answer control; skipping the `mermaid reader-diagram` block | 80–200 | WEB-NOTEBOOK's answer-control requirements once ADR-0041's revision adds them |
| 7 | SRV-TUTOR | No `graph` item's key or diagram edges in the text sent for a focused `check` cell (ADR-0044 already keeps keys out) | 1–10 | FR-TUTOR-5 |
| 8 | SRV-SKILLS (draft) | Its note "Diagram roles by concept state: a future catalogue row" becomes "not a catalogue row (ADR-0047 Decision 5)" | 1 | none (draft) |
| 9 | docs/roadmap.md, docs/progress.yaml | One sentence in the WEB-RENDER row naming every affected spec (A4; one row by the coordinator's scope for this change); an owner task to accept this ADR; WEB-DIAGRAM and `diagram-cost` gated on it | 1 + tasks | none |

## Open questions

Each has the agent's recommended answer.

1. **Accept Excalidraw 0.18.1, patched at build time by the fail-closed plugin, CSP unchanged, Mermaid the notebook fallback (Decision 1)?** Recommended: yes. It is the option you chose, and the patched build passed its pre-registered rule on the first run.
2. **The `graph` grading rule.** Exact set equality, no partial credit (recommended), or "every expected edge present and none reversed, extra edges allowed"? Exact equality is stricter on a learner who adds a true but unasked edge. The given nodes, a stem that names the one relation asked for, and the dispute path keep that rare.
3. **The role table of Decision 5** (new → worked, learning → completion, gap → draw, mastered → none, disputed → worked)? Recommended: yes, as an initial policy value, with `visual-moments` as the evidence for changing it.
4. **Drawing time.** At most 1 graph item per concept and 2 per lesson, and 3 minutes each in a review session (recommended)? This answers the visual note's open question 2 for v1: about 6 minutes of drawing at most per lesson, out of the 60-minute day.
5. **Hub and course maps.** Native SVG, decided separately when the hub is specified (recommended), or Excalidraw everywhere? This ADR covers lessons only.
6. **The look.** `roughness` 0, clean lines that fit Calm (recommended), or 1–2, hand-drawn?
7. **Upgrades.** Stay on 0.18.1 until a security advisory or a needed fix, and upgrade only with a new table and a passing harness (recommended)?
8. **`diagram-cost`.** A paid spike of two L02 compiles under the $8 cap each. Run it after `prerequisites-cost` and `principle-pair-cost` (recommended, so its formula includes their measured parts), or jointly with one of them?

## Sources

- docs/research/visual-learning-excalidraw-2026-12.md (2026-12-04): sections 2–7 and the sources they cite (Schroeder et al. 2018, doi:10.1007/s10648-017-9403-9; Fiorella & Mayer 2016, doi:10.1007/s10648-015-9348-9; Renkl & Atkinson 2003, doi:10.1207/S15326985EP3801_3; Kalyuga et al. 2003, doi:10.1207/S15326985EP3801_4; SketchJudge, arXiv 2601.06944; DIAGRAM-FAIL-BENCH, NeurIPS 2026 listing).
- spikes/excalidraw-csp/README.md and RESULT.md (2026-12-04): run 3 (unpatched, FAIL) and patched run 1 (PASS); every measured number above. spikes/excalidraw-csp/patch/excalidraw-patch.ts: the patch table.
- deploy/Caddyfile, site `localhost`: the CSP and the `/assets/*` file-only route.
- ADR-0004, ADR-0005, ADR-0009, ADR-0013, ADR-0039 (A1–A9, B8), ADR-0041, ADR-0043, ADR-0044, ADR-0045; spec/modules/WEB-RENDER.yaml, WEB-UI.yaml (FR-UI-9, INV-UI-4), WEB-NOTEBOOK.yaml, SRV-LEARNER.yaml (draft, FR-LEARNER-13, FR-LEARNER-23), SRV-PIPELINE.yaml, SRV-SKILLS.yaml (draft).

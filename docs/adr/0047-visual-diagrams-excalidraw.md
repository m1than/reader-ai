---
id: ADR-0047
title: Visual diagrams — Excalidraw 0.18.1 patched at build time for lesson diagrams and learner canvases (CSP unchanged, Mermaid the notebook fallback), `diagram/v1` written by the model and drawn by code, a machine-graded `graph` answer type, diagram events read by no rule, diagram roles by concept state as a view (amends ADR-0004, ADR-0005, ADR-0009, ADR-0013, ADR-0039, ADR-0041)
status: proposed
date: 2026-12-05
verified_by: "proposed: WEB-DIAGRAM tests — the build plugin fails the build closed on another version, another sha256, a changed match count, a missing row, a module outside the pinned dist/prod/ and an esm.sh or CSS data: URL in the output; under the production CSP the built app raises 0 securitypolicyviolation events and makes 0 requests to another origin while a lesson diagram is viewed, completed and drawn, a graph item is answered, and paste (keyboard and context menu), drop and blocked shortcuts are tried (WEB-UI INV-UI-4 extended); the built Storybook makes 0 requests to another origin and loads every font and patch asset; validateScene refuses link, image, embeddable, iframe, magicframe, frame, a foreign font, files and oversize scenes; SRV-LEARNER vectors for `graph` grading (shared with WEB-DIAGRAM), the review-minutes cut and the role function; a property test that replaying a log with and without diagram_shown and diagram_drawn rows gives the same concept state, statements and routes; a test that graph items never enter the re-check or dispute pool; SRV-LESSON tests that the store writes every Mermaid fallback from its spec whatever the stored bytes held, idempotently, and that the fallback has exactly one fence and parses back to its diagram's graph; trace-check green"
revisit_when: "proposed: a CSP violation or a request to another origin is found in the built app on a diagram path; an Excalidraw upgrade is needed (a security advisory against 0.18.1 or a fix the integration needs) and the spike harness does not pass under the new patch table; the visual-moments spike reports 'not shown'; or, over at least 30 first-attempt graph answers (chosen), first-attempt accuracy on graph items is more than 0.15 (chosen) below that on the other machine-graded check items of the same concepts and the 95% Newcombe interval of the difference excludes 0"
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
  - Not part of the rule and not reproducible from the repository (a scratch config): of four full builds, one untampered build exited 0 and three tampered builds exited 1, one each on a changed anchor, a changed sha256 and the `development` condition. The `development` build stopped at the row check, so the module-graph walk has fired only in the unit tests.
- **The patch** is a Vite plugin (`spikes/excalidraw-csp/patch/excalidraw-patch.ts`, build only, `load` hook). It applies 9 rows, declared as data, to 3 files of `dist/prod/` pinned by sha256: it drops the esm.sh fallback, turns 4 module `data:` images and 7 CSS `data:` URLs into 7 emitted same-origin assets (3,027 B), replaces three cursors with CSS `crosshair` or nothing, and removes "Add to library" and "Copy to clipboard as SVG" from the context menus.
- **What the patch does not do** (measured):
  - a hostile scene still keeps a `link` and renders an `iframe` element as a sandboxed `srcdoc` frame, so a scene validator is the only line against those elements;
  - `exportToSvg` still raises 9 `style-src-attr` violations and 1 `unsafe-eval` violation;
  - `vite dev`, Storybook dev and Vitest stay unpatched. Storybook's build was not run under the plugin.
- **Not exercised by the harness:** paste (keyboard or context menu), drag-and-drop, import, the laser and image tools by shortcut, the library sidebar by keyboard (RESULT.md, "What PASS means here").
- **Open after the patch** (the result reviewer's probe, not the harness): `f` creates a frame (a hidden tool answers its shortcut); the hidden library trigger keeps keyboard focus; Cmd+K adds a link to another origin inside a session; view mode keeps its menus.
- **Bundle**, gzip level 9: lazy JS 358,747 B, its CSS 21,724 B; 83 dynamic chunks, 1,358,000 B, load only when used.

**Constraints already decided:**
- ADR-0013's rendering matrix lists Mermaid (`securityLevel: strict`) for diagrams. WEB-RENDER defers Mermaid to stage 4b and never creates an SVG blob: a top-level SVG blob URL runs script in the app origin.
- ADR-0009: every claim cites a span; fact-check gives one verdict per claim; G2 sees a deterministic function of the last model-written revision (SRV-PIPELINE FR-PIPELINE-8 (d)).
- ADR-0041 (accepted): only counted, machine-graded, first-attempt `check` answers move concept state; no model decides mastery; `detail` is never model-written; adaptation is route-only (C1); route actions are suspended while a concept is `disputed`. `requires` edges are proposed by the `prerequisites` stage after the checks, approved at G2, and not fact-checked. Review sessions hold at most 10 items, counted at 1 minute each, shortened to the minutes left with at least 1 item; re-checks are capped at 5 a session.
- ADR-0043 (accepted): a review session is its own session; every session serves its due re-checks first, then review items; `served_as` is set by the server; its reports are split where an item property confounds them (its Decisions 2 and 5).
- ADR-0044 (accepted): runtime moves select G2-approved items and write `serve` rows. Its Decision 3 lists "diagram role by state" as not catalogued, waiting for this ADR, and "diagram slots" as `proposed` in `skills_plan`. Its Decision 8 expects the notebook-stage output cap (32,000 tokens) to truncate revise at about 4 taught concepts once ADR-0041's items and A1 are in.
- spikes/learner-rules part 1: the re-check cap of 5 is hit on 96% of simulated study days.
- ADR-0039 B8: `personal-use` source text never leaves the host by an unlisted path.
- ADR-0045: nothing is shared with another person, so learner drawings stay private learner data (the visual note's open question 6 is moot).
- ADR-0046 (accepted): a versioned goal profile per learner and course. Among a review session's items and inside each state tier of the re-check cap, goal-relevant concepts come first (its Decision 4, O1 until `goal-route-order` decides); `session_start` gains a server-written `goal_version` and `serve` rows a server-written `goal_relevant`; no goal field is read by a state rule. That order is across concepts; this ADR's order (Decision 4) applies within one concept's route, so the two compose.
- SRV-LEARNER (approved 2026-12-05 and built): `learner_events` with CHECK lists on `kind` and `answer_type`, the `event_contract`, the pools of FR-LEARNER-23 and the review cut of FR-LEARNER-4 (c) and FR-LEARNER-13. Everything this ADR changes there is an H2 change of approved ids (Rework row 4).
- `budget.live_runs_usd` (docs/progress.yaml, 2026-12-06): $90 after the owner's confirm round 6 (docs/decisions/2026-12-06-owner-confirm-6.md), of which $46.04 is spent, so $43.96 is left. `prerequisites-cost` and `principle-pair-cost` ran jointly on 2026-12-05 for $3.26 (spikes/prerequisites-cost/RESULT.md): `prerequisites-cost` undecided (run 1's draft stopped at 32,000 output tokens) and `principle-pair-cost` fail, so A1 stays off. The owner chose a `prerequisites-cost` re-run after a fix of the draft's output headroom, bounded by the $12.74 left of its budget line `prereq_cost_by_agent`.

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
- **Storybook.** Its build (`npm run build-storybook`) applies the same plugin, so its stories load the patched package and make no request to another origin. WEB-UI's test server serves the built Storybook without the app's CSP (its built pages carry inline scripts), so no CSP claim is made for it; serving it under Caddy at `/storybook` is ADR-0013's stage-4b item and settles its header and asset route there. Storybook's base is relative (`./`), so asset URLs are made to resolve under `/storybook/`: the runtime font path is an absolute URL built from the build's base and the document, and the plugin writes each patched CSS URL relative to the stylesheet that holds it. `vite dev`, Storybook dev and Vitest stay unpatched and carry no CSP, so they probably send the run-3 font requests to esm.sh (font file names only, no content; inferred from F1, not run). They are tools on the owner's machine, never a served page. Every CSP assertion runs against the built app only.
- **Upgrades.** An upgrade of Excalidraw is a new patch table and a re-run of the spike harness, or its successor in `e2e/`, under the unchanged CSP. The pin moves only on PASS. A failed re-run keeps 0.18.1 and goes to the owner.
- **The CSP stays as it is.** No `data:`, no `'unsafe-inline'`, no `'unsafe-eval'`, no frame source. A change that needs one is a new ADR.
- **What the integration never does:** call `exportToSvg` or create an SVG blob (WEB-RENDER), mount the collaboration, share-link, library, text-to-diagram, AI or embed UI, or reach any host other than the app's origin.
- **Accepting a scene.** Every scene the app accepts or emits passes a validator, `validateScene`. It refuses `link` on any element; the `image`, `embeddable`, `iframe`, `magicframe` and `frame` element types (`frame` is harmless but belongs to a hidden tool); a font family other than the one the canvas uses; a non-empty `files` map; and oversize scenes. It runs on every scene served to the component and before any scene is stored. Under this CSP it is the only line against `iframe` elements (measured).
- **Paste, drop and shortcuts.** The harness never exercised them, so the integration does not rely on the package's handlers:
  - the canvas accepts no paste. In 0.18.1 (read in `dist/prod/index.js` for this ADR, not run) the package's paste handler adds HTML ("mixed") content before it calls its `onPaste` hook, and the context menu's "Paste" calls that handler directly, with no DOM `paste` event. So three lines are needed: keyboard `paste` events bound for the canvas are stopped in the capture phase before the package's document listener; the context menu's "Paste" item is hidden and a click on it is cancelled; and `onPaste` returns false for whatever still reaches it. Image paste is refused by the package itself once its image tool is off (`isToolSupported("image")`, same reading);
  - `drop` and file `dragover` events inside the canvas are stopped in the capture phase before the package sees them;
  - keyboard shortcuts on the canvas pass through an **allow-list** of the keys its views need; every other combination is stopped before the package's handler, which covers open, save, export, link, help and every hidden tool;
  - inside a session, a change that adds a link or a refused element, or that unlocks, moves or deletes a given node, is undone at once by a guard on the canvas's change handler.
- **Scope.** Lesson diagrams (Decision 2) and learner canvases (Decisions 3 and 5). Read-only maps of the `requires` graph (the hub, a course, the visual note's prerequisite strip for a lesson) are not decided here: the note recommends native SVG for them (open question 5).
- **Loading.** The canvas loads lazily, only on a lesson that has a diagram. Fonts are served under the build's `assets/` path, where a miss is a 404, never the SPA's `index.html` (the Caddyfile already serves `/assets/*` as files only).
- **Mermaid stays.** ADR-0013's Mermaid renderer stays for Mermaid blocks in lesson markdown, and Mermaid is the notebook fallback (Decision 2), meant to keep the `.ipynb` readable in Jupyter and VS Code (ADR-0004). That those tools render the fallback's fence is a hypothesis, checked in SRV-LESSON's revision.
- **Fallback.** When the canvas chunk fails to load, the app shows the diagram's text equivalent.

**2. `diagram/v1`: the model never draws.**

*The spec.* A diagram is a small JSON object, validated by a JSON Schema in SRV-LESSON:
- `id` (`dia:` and at most 64 characters (*chosen*), unique in the revision); `concept`, the one `con:` id the diagram is about, or none;
- `nodes`: 2–12 (*chosen*), each `{id, label, concept?, cite?}`;
- `edges`: 1–16 (*chosen*), each `{id, from, to, rel, label?, cite}`, with `rel` ∈ {`causes`, `part_of`, `produces`, `flows_to`, `contrasts`}. An edge never joins a node to itself, and no two edges share (from, to, rel). An edge's fact-check verdict and credibility live in the fact report, not on the edge;
- `blank`: the node and edge ids a completion view hides.

`requires` is not a diagram relation. It is the registry's relation, proposed after the checks and approved at G2 (ADR-0041 Decision 4), so a compile-time diagram could not be checked against it. Maps of it are the read-only maps left out of scope above.

*Ids and labels.* Node and edge ids match `[a-z][a-z0-9_-]{0,31}`, so at most 32 characters (*chosen*). In a scene, a node's or an edge's element id is the composite `<diagram id>/<node id>` or `<diagram id>/<edge id>`, unique across the diagrams of a page. A label is one line: at most 60 characters for a node and 40 for an edge (*chosen*), with no control, zero-width or bidi characters, no backtick and no `%%`. The schema has no URL, markup or coordinate field. With those rules and the escaping below, injected text can at most produce a wrong label.

*Where diagrams live.* The notebook metadata holds `reader.diagrams`, a list of at most 3 specs per lesson (*chosen*, visual note 7.2), an ADR-0004 amendment. An `explain` or `tradeoff` cell shows one by naming its id in `reader.diagram`; a `graph` item names one in its answer (Decision 3). A `lab` cell shows none: its source is code that lab verification runs and hashes. A diagram a graph item names is shown by no cell, so its edges, the item's key, appear in no cell source, no rendered view or text equivalent before the attempt, and no text sent to the tutor. Like every key, they sit in the notebook metadata.

*What code does with a spec:*
- turns it into Excalidraw elements: one layered layout, left to right, `convertToExcalidrawElements` with the composite element ids `<diagram id>/<node id>` and `<diagram id>/<edge id>` (never regenerated), and provenance in `customData`;
- writes the text equivalent ("A → causes → B" lines in the course language), hiding what the view hides (blanked labels and edges in completion, every edge in draw);
- writes the Mermaid fallback, with one implementation in Python (SRV-LESSON):
  - SRV-LESSON's store writes it, on every revision it stores, whoever wrote the bytes (a pipeline stage or the owner): it removes every fenced block whose info string is `mermaid reader-diagram` from the sources of markdown cells (never code cells), then appends one, written from the spec, to the source of each cell that shows a diagram. The same store refuses a revision in which a cell's `reader.diagram` or a graph item's `diagram` names no spec, or a graph item's `rel` has no edge in its diagram. The step is idempotent, so a stored revision reads back and writes again byte for byte, and a model or an owner can never leave a block out of step with its spec;
  - because every stored revision, including the last model-written one (M), already holds the blocks the store wrote, the G2 function F of M (FR-PIPELINE-8 (d)) needs no change;
  - nodes get generated ids (`n1`, `n2`, …), never the spec's ids, some of which Mermaid reserves (`end`, `graph`); each label is written quoted, with `"`, `#`, `<`, `>` and `&` as Mermaid's entity codes, and a label holding `%%` is refused by the schema (Mermaid's comment and directive marker);
  - the block has exactly one fence and parses back to the spec's graph (a property test);
  - the app recognises the block by its info string and does not render it a second time.

*Where diagrams come from:*
- **The drafter**, as compile-time content approved at G2. In v1 the diagram slots are not a `skills.yaml` row: the drafter prompt asks for up to 3 diagrams, shown on `explain` or `tradeoff` cells or named by graph items, and the rules check them. ADR-0044 Decision 3's `proposed` "diagram slots" in `skills_plan` stay its later home; moving them there is a catalogue change under ADR-0044 Decision 8. A `check` cell never shows a diagram, so no shown diagram sits next to the keys of its items. Every edge is a templated claim ("A *rel* B") with its citation, fact-checked with one verdict per claim (an ADR-0009 amendment).
- **The owner**, through a revision written outside the pipeline: SRV-LESSON's `fixture` stage today, and the owner's lesson editing when WEB-AUTHORING (roadmap stage 5) adds it. The schema and the store's checks apply and the store writes the fallback; fact-check does not, as for any content the owner writes.

*The gate for drafter-written diagrams.* They, and so every drafter-written `graph` item, are enabled only after a paid spike, `diagram-cost`, passes. Its rule is written here before it runs (ADR-0039 A6). It makes two compiles of L02 whose drafter prompt asks for exactly 3 diagrams, under the notebook-stage output cap in force. It passes iff, on both runs:
- ADR-0041's cost formula (with every drafter change enabled at the time) is ≤ $8;
- no notebook stage stops at `max_output_tokens`;
- the revision that reaches G2 holds at least 1 diagram, and at least 80% (*chosen*, visual note 7.2) of its edge claims are `supported` at the last fact-check pass. A run with no edge claim fails.

It reports the added output tokens per diagram, the first-try rule pass rate, and the owner's G2 rating of each diagram ("helps / neutral / misleading"). It is its own task, at most $16 (two runs under the $8 cap). On 2026-12-06, $43.96 of `budget.live_runs_usd` ($90) is left; the `prerequisites-cost` re-run, bounded by $12.74, comes first, and `diagram-cost` runs after it under its own budget line, which needs the owner's decision (open question 8).

**3. The `graph` answer type (amends ADR-0041 Decision 1).** A fifth answer type, machine-graded: `{type: graph, diagram, rel}`.
- **The key, derived by code.** `diagram` names a spec in the same revision's `reader.diagrams`. The given nodes are that diagram's nodes, and the key is the set of its edges whose `rel` is the item's `rel`, as ordered pairs (from, to), at least 1. `rel` is never `contrasts`, a symmetric relation. Verifying those edges is the key's verification: fact-check for a drafter-written diagram, the owner's own edit otherwise (Decision 2). The stem asks for exactly those relations ("draw every *causes* arrow between these").
- **The item.** It is a `check` item and names exactly one concept, like every graded item. That concept is in the lesson's `teaches`, so it has ADR-0041's 2 required non-graph items (below).
- **Limits.** At most 1 per concept and 2 per lesson (*chosen*), inside the check cell's cap of 20. A lesson that teaches 10 concepts uses all 20 places for ADR-0041's 2 items per concept, so it has room for no `graph` item.
- **Before the attempt.** The UI hides the key and shows only the given nodes, and the text equivalent lists the nodes only, as it hides every key (ADR-0041 Decision 1). After the outcome it shows the reference diagram with the difference.
- **The response** is a set of ordered pairs of given node ids. The keyboard form ("A → B", the item's `rel` shown as the verb, chosen from the given nodes) produces the same set as the canvas. The canvas reads the scene this way:
  - a given node is the shape whose element id is `<diagram id>/<node id>` for that node; a copy of it (a duplicate carries the same `customData`) is a new shape, not the node;
  - an arrow is an edge only if it is bound at both ends to given nodes and has exactly one arrowhead. An end arrowhead gives (start, end) and a start arrowhead gives (end, start). An arrow with both arrowheads or none is counted as undirected and is not an edge;
  - free text is a text element whose container is no live element; a text bound to a shape or an arrow (a node's label, an edge label) is not free text;
  - unbound or undirected arrows, free text and new shapes are not edges. The UI counts them and asks the learner to confirm ("Submit anyway") before submitting; only the pairs are graded.

  The server deduplicates the pairs. It refuses the whole answer, recording nothing, when a pair names an unknown node or is a self-loop, or when there are more than 32 pairs (*chosen*); the client checks the same before it posts.
- **The grading rule** (*chosen*, open question 2). The server grades. With key K and response S, after deduplication:
  - **reversed** is the set of pairs (a, b) in K ∖ S whose reverse (b, a) is in S ∖ K;
  - **missing** = |K ∖ S| − |reversed|, and **extra** = |S ∖ K| − |reversed|, both ≥ 0;
  - the outcome is `correct` iff S = K. An empty or absent response is `skipped`. There is no partial credit, because ADR-0041's outcomes are binary.
  - The server writes the three counts into `detail`, which no rule reads.
- **Counting.** A graph answer counts like any machine-graded `check` answer (ADR-0041 Decision 3: first attempt per item and session).
- **Outside the re-check and dispute pools** (amends ADR-0041 Decision 3). The re-check and dispute item of a concept is its least recently answered machine-graded check item that is not a `graph` item. Re-check slots are budgeted at 1 minute, and the cap of 5 is already saturated on 96% of simulated days.
- **The 2 required items.** ADR-0041's "at least 2 machine-graded check items per taught concept" counts non-graph items only, so every concept with a graph item stays re-checkable.
- **A known confound, stated as ADR-0043 does.** Exact equality over up to 16 edges is probably harder than a choice item. With the error run at 2, two drawing slips on one concept give `gap`, and one resets a mastery streak. learner-rules therefore also reports by `answer_type`, as ADR-0043 Decision 5 does by facet, and this ADR's `revisit_when` watches the gap between graph and other items.

**4. Draw-it moments in review sessions (amends ADR-0041 Decision 6 (a)).** A gap concept's graph items join its review pool with its check and recall items (ADR-0043: `served_as = review`).
- **Budget.** They take places in the review session's **10-item budget**, never a re-check slot.
- **Minutes.** A session's minutes are the sum of its items' minutes: 3 for a graph item (*chosen*, open question 4) and 1 for any other item.
- **The guaranteed item first.** When the review route is written (SRV-LEARNER FR-LEARNER-13), its item list starts with the concept's first non-graph item in pool order, then the rest of the pool in pool order. One always exists, because the concept is taught and has 2 non-graph check items. This order applies within one concept's route; ADR-0046's goal-relevant order, which is across concepts, is unchanged.
- **The cut** replaces today's item-count cuts with a minutes cut, at the same two points: when the route is written (FR-LEARNER-13, over that list; today `max(1, minutes_per_day // minutes_per_item − recheck.cap)` items) and again at session open (FR-LEARNER-4 (c), over the route's stored list; today `max(1, minutes_per_day // minutes_per_item − |a| − |b|)` items). Both `max(1, …)` counts are replaced by this rule; with no `study_plans` row the caps stay as they are (`review.max_items` at the route, the route's item count at session open).
  - The minutes left are `minutes_per_day` minus 1 minute for each re-check slot (`recheck.cap` at the route; at session open, each re-check and dispute item already scheduled, |a| + |b|).
  - The first item is always kept (ADR-0041's "at least 1 item"). Each later item is kept while it fits in the minutes left; a graph item that does not fit is skipped, and the next item that fits is taken. The route's `minutes` is the sum of its kept items' minutes, no longer items × `minutes_per_item`.
  - At session open the cut runs after ADR-0043's skip of items already scheduled in the session (a due re-check of the same item). The item always kept is then the first remaining non-graph item. If none remains, nothing is guaranteed: a remaining graph item is served when it fits in the minutes left, by the same rule, and otherwise the session serves no review item for the concept, which its re-check already covers.
  - For a revision that never passed the rules (a fixture), a concept may lack a non-graph item; the list then starts with the pool's first item, so the route writer is total.
  - Example: pool [graph g, check c1, check c2], so the list is [c1, g, c2]. With 10 minutes the route holds [c1, g, c2]. At a session open with 3 minutes left it serves [c1, c2] (g needs 3 after c1's 1); with 4 left, [c1, g]; with 0, [c1].

**5. Diagram roles by concept state, a view (amends ADR-0041 Decision 6).** A diagram shown by a cell is shown in one of four roles, chosen by a pure function of its `concept`'s state:

| State | Role | What the learner sees |
| --- | --- | --- |
| `new` | worked | The full diagram, locked |
| `learning` | completion | The diagram, locked, with each `blank` label shown as "?" and each `blank` edge absent; the learner types the missing labels into fields beside the diagram and draws the missing edges, then sees the reference. With an empty `blank`, the worked view |
| `gap` | draw | The given nodes; the learner draws the edges, then sees the reference and the difference over all the diagram's edges |
| `mastered` | none | A collapsed "Show diagram" control; opening it shows the worked view (expertise reversal) |
| `disputed`, or no learner state | worked | Role adaptation is suspended |

- **Policy.** The table is a policy value in `rules.yaml` (A5). A diagram with no `concept` is always worked.
- **When the role is fixed.** At session open, the server computes each role from the state replayed up to the session's `session_start` row, stores the roles with the `rules_version` and `registry_version` it used on that `session_start` row, in their own server-written columns (`diagram_roles`, a map from diagram id to role, `rules_version` and `registry_version`; never in `detail`, so copying them is no decision on `detail`, which ADR-0043 forbids; ADR-0041's export and deletion rules cover them), and serves them with the pinned revision. A role does not change inside a session, and `diagram_shown` copies it from there (Decision 6). A dispute raised during a session suspends role adaptation from the next session.
- **What learners will see first.** A lesson's own `teaches` concepts are `new` in its first session, so they get the worked view there. Completion and draw appear when the lesson is revisited, and on diagrams about concepts taught earlier.
- **What a role is not.** A role is a view: it writes no revision, no `learner_routes` row and no `serve` row, and it is not a move. So it is not a `skills.yaml` row; this settles ADR-0044 Decision 3, row 8.
- **Not graded.** Completion and draw views are not graded and never counted; only graph items are. A typed label is compared with the reference after trimming and Unicode NFC normalisation, for display only.
- **Until SRV-LEARNER's revision serves roles** (Rework row 4), every learner gets the worked role.

**6. Diagram events, read by no rule (amends ADR-0041 Decision 2).** Two kinds join `learner_events`:
- **`diagram_shown`.** The client posts it when a cell diagram's view is first displayed in a session, with the session, cell and diagram ids only. The server copies the learner, lesson, revision, cell and concept from the pinned revision, and `diagram_role`, `rules_version` and `registry_version` from the session's stored roles; the client never supplies them. A view in the `none` role posts it only when the learner opens it. A graph item's canvas posts none: its answer is its record.
- **`diagram_drawn`.** The client posts it when the learner submits a completion or draw view: the edge pairs the learner drew (read as for a graph answer, the edges the view already showed left out, at most 32), and the counts of unbound and undirected arrows and free text (each at most the scene's element cap) in `detail.client`. The server checks the node ids and writes into `detail` the counts of missing, reversed and extra pairs against the pairs the view hid (all the diagram's edges in draw, the blanked edges in completion), computed as in Decision 3 with one difference: a `contrasts` edge matches a pair in either direction. Edges with the same (from, to) and different `rel` count as one pair. Matching runs in a fixed order: drawn pairs first match hidden directed pairs exactly, then each hidden `contrasts` edge takes a remaining drawn pair in either direction, and missing, reversed and extra are counted over what is left. A vector pins it: hidden edges A *contrasts* B and B *causes* A; a drawn (B, A) gives missing 1 (the `contrasts` edge), reversed 0, extra 0; drawn (A, B) and (B, A) give 0, 0, 0; a drawn (A, B) alone gives missing 1 (B *causes* A), reversed 0, extra 0.
- **One per session.** Each kind has a server-derived id from (learner, session, diagram, kind), written with insert-or-ignore, so it occurs at most once per diagram per session. Today SRV-LEARNER's `event_contract` requires a client `id` for every kind and refuses a version-5 one. Allowing these two kinds without a client id (an `id` in their body is refused; the server derives a UUIDv5) changes approved ids with their tests (H2: `event_contract`, FR-LEARNER-5; Rework row 4).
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
  - Drafter-written diagrams add output to a notebook stage that ADR-0044 already expects to truncate; `diagram-cost` measures it, and they wait for it.
- **The first slice** needs no model call: the integration (WEB-DIAGRAM) with diagrams written outside the pipeline (a fixture lesson today), worked for everyone until SRV-LEARNER's revision (Rework row 4) serves roles. Drafter-written diagrams arrive with `diagram-cost`.
- **Drawing time per lesson** is bounded: at most 3 diagrams, of which at most 2 graph items.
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
| ADR-0013 | Rendering matrix, row "Diagrams" | Mermaid, `securityLevel: strict` | Lesson diagrams and learner canvases: Excalidraw 0.18.1, pinned, patched at build time by a fail-closed plugin, lazy, CSP unchanged, `validateScene` on every scene, no paste, drop stopped, an allow-list of shortcuts, no `exportToSvg`. Mermaid blocks in markdown: Mermaid as before; Mermaid is also the notebook fallback | Decision 1; the owner's choice of 2026-12-04 |
| ADR-0004 | Cell kinds and metadata | Kinds and metadata as ADR-0041 and ADR-0044 left them | Notebook metadata `reader.diagrams` (at most 3 `diagram/v1` specs); an `explain` or `tradeoff` cell names one in `reader.diagram`; the store writes a Mermaid fallback block (info string `mermaid reader-diagram`) into its source on every stored revision; check items may have `answer.type: graph`, whose diagram no cell shows | Decisions 2, 3 |
| ADR-0009 | "Every claim cites a span"; the checks | Claims are `explain` claims and `changed`/`erratum` cells | Every edge of a drafter-written diagram is also a claim, cited and fact-checked; the rules stage checks diagrams and graph items. G2's deterministic function is unchanged, because the store writes the fallback into every stored revision | Decision 2 |
| ADR-0005, ADR-0039 | Compile cost; notebook-stage output cap | As ADR-0041 and ADR-0044 left them | Plus drafter-written diagrams, unmeasured until `diagram-cost`, whose rule is in Decision 2; the $8 cap is unchanged | Decision 2 |
| ADR-0041 | Decision 1, answer types | `choice`, `number`, `exact` (machine-graded), `self` | Plus `graph` (machine-graded, exact edge-set equality, key derived from a verified diagram: fact-checked when the drafter wrote it); its concept is taught by the lesson; at most 1 per concept and 2 per lesson; inside the cap of 20; not counted toward the 2 required items per taught concept | Decision 3 |
| ADR-0041 | Decision 2, event kinds | `answer`, `recall_rating`, `lab_run`, `dispute`, `decline`, `session_start`, `session_end`, plus ADR-0043's `serve` and ADR-0046's server-written `goal_version` on `session_start` and `goal_relevant` on `serve` | Plus `diagram_shown` and `diagram_drawn`, server-derived ids, `diagram_role`, `rules_version` and `registry_version` copied by the server from the roles stored in their own columns on the session's `session_start` row (`diagram_roles`, `rules_version`, `registry_version`); read by no rule | Decisions 5, 6 |
| ADR-0041 | Decision 3, re-checks and disputes | The concept's least recently answered machine-graded check item | The same, excluding `graph` items | Decision 3 |
| ADR-0041 | Decision 6, route adaptation | Two route actions (ADR-0044 adds runtime moves); review items counted at 1 minute, at least 1 item; ADR-0046 orders review items goal-relevant first across concepts | Plus diagram roles, a view by concept state that writes nothing and is suspended while `disputed`; review sessions may serve graph items within the 10-item budget at 3 minutes each, and the item-count cut becomes a minutes cut; a review route's list starts with a non-graph item, the one always kept | Decisions 4, 5 |
| ADR-0041 | Consequences, Forbidden | Its list, with ADR-0043's, ADR-0044's and ADR-0046's additions | Plus this ADR's seven items | Consequences |

ADR-0043 is not amended: reporting by `answer_type` (Decision 3) is offered as its Decision 5 offers the split by facet, and changes no value. Whatever the table does not name stays in force (A2). This ADR adds one pointer line each to ADR-0004, ADR-0005, ADR-0009, ADR-0013, ADR-0039 and ADR-0041 (A3).

## Rework (A8)

| Order | Artifact | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | WEB-DIAGRAM (new, `status: draft` in this change) | The build plugin and its tests (moved from the spike, with the result review's hardening), `diagram/v1` conversion, text equivalent, `validateScene`, `fromScene`, the lazy canvas with the hidden UI, the paste refusal, the drop stop, the shortcut allow-list, the in-session guard, the views of Decision 5, the keyboard form, the stories | 900–1,500 | none |
| 2 | WEB-UI | The exact pin; the plugin in the app and Storybook builds; `web/patch/**` among the stale-build inputs; INV-UI-4 also covers a lesson with a diagram in each view and a graph item; FR-UI-9's `data:` scan covers the patched chunks | 20–60 | INV-UI-4, FR-UI-9 |
| 3 | SRV-LESSON (with V.lesson-graded-cells) | `cell.schema.json`: `reader.diagrams`, `reader.diagram` (on `explain` and `tradeoff` only), `answer.type: graph` with its bounds; the Mermaid fallback writer in the write path (FR-LESSON-4), idempotent, on every stored revision, markdown cells only; the refusal of dangling diagram references and of a graph `rel` with no edge; its golden vector, a parse-back property and one parse by Mermaid itself; whether Jupyter and VS Code render the fence | 100–200 | VEC-LESSON-1; FR-LESSON-4 (the write path writes the fallback) |
| 4 | SRV-LEARNER (approved 2026-12-05 and built; a revision through deep-reviewer, since it touches events, ids and jobs) | `answer_type` `graph` and its grading (VEC-DIAGRAM-3 shared); graph answers counted; graph items out of the re-check and dispute pools; review minutes by weight, the guaranteed item first and the minutes cut at both points; the role function, its `rules.yaml` table and the roles stored on `session_start`; kinds `diagram_shown` and `diagram_drawn` with server-derived ids; new columns and a migration; export and import of the new kinds and columns; reports by `answer_type` | 400–700 with tests (re-estimated: approved code and its tests change, plus a migration) | FR-LEARNER-2 and the `learner_events` table: the CHECK on `kind` gains `diagram_shown` and `diagram_drawn`, the CHECK on `answer_type` gains `graph`, new columns `diagram_id`, `diagram_role`, `diagram_roles`, `rules_version`, `registry_version`, a new Alembic migration (test_migration_db.py); FR-LEARNER-3: the roles, `rules_version` and `registry_version` stored on `session_start` and returned in the open body; FR-LEARNER-4 (c): the review cut `max(1, minutes_per_day // minutes_per_item − \|a\| − \|b\|)` becomes the weighted minutes cut (test_serve.py); FR-LEARNER-5 and `event_contract`: `common.required` `[id, kind, session_id]` and "not version 5" gain the exception of the two server-derived-id kinds, their rows are added, and `answer.response` (today only null, a number or a string, so a list of pairs is refused) admits for `graph` a list of at most 32 pairs of node-id strings (test_contract.py, test_events_db.py); FR-LEARNER-6: `graph` grading by Decision 3; FR-LEARNER-9 (a): `counted` answer types gain `graph`; FR-LEARNER-13: the list starts with the guaranteed item, the route cut becomes the minutes cut, and `minutes` = the sum of item weights instead of items × `minutes_per_item` (test_diagnose_db.py); FR-LEARNER-23: the `recheck` pool, which today takes every machine-graded `answer_type`, excludes `graph`; FR-LEARNER-17 and INV-LEARNER-3: export and import carry the new kinds and columns (test_export_db.py); VEC-LEARNER-1 (rules.yaml: `counted`, the role table, review minutes per answer type); VEC-LEARNER-2 (graph answer cases) |
| 5 | SRV-PIPELINE (complex area; deep-reviewer approval) | Diagram requests in the drafter prompt; diagram rules (schema, at most 3, labels, ids, no self-loop or duplicate edge, a cell `reader.diagram` and a graph item's `diagram` resolve, no cell shows a graph item's diagram, a graph item's `rel` is not `contrasts` and has an edge, its concept is in `teaches`, 1 per concept and 2 per lesson, the 2 required items counted without graph items, no diagram on a `lab` or `check` cell); edge claims to fact-check; G2 shows each diagram; `diagram-cost` first | 150–350 | FR-PIPELINE-3 (prompt inputs); FR-PIPELINE-4 (fact-report keys gain edge claims); FR-PIPELINE-8 (the G2 report shows diagrams; F unchanged); FR-PIPELINE-13 (task budgets); FR-PIPELINE-24 (rules); VEC-PIPELINE-7 (rule cases) |
| 6 | WEB-NOTEBOOK | The diagram slot in `explain` and `tradeoff` cells; the graph answer control; skipping the `mermaid reader-diagram` block | 80–200 | WEB-NOTEBOOK's answer-control requirements once ADR-0041's revision adds them |
| 7 | SRV-SKILLS (draft) | Its note "Diagram roles by concept state: a future catalogue row" becomes "not a catalogue row (ADR-0047 Decision 5)"; diagram slots are not a row in v1 (Decision 2) | 1–3 | none (draft) |
| 8 | docs/roadmap.md, docs/progress.yaml | One sentence in the WEB-RENDER row naming every affected spec, and A4's sentences in the other affected rows (SRV-PIPELINE, SRV-LESSON, SRV-LEARNER, WEB-NOTEBOOK, WEB-UI) (this change); the tasks — an owner task to accept this ADR, WEB-DIAGRAM and `diagram-cost` gated on it — in docs/progress.yaml | 1 + 5 + tasks | none |

## Open questions

Each has the agent's recommended answer.

1. **Accept Excalidraw 0.18.1, patched at build time by the fail-closed plugin, CSP unchanged, Mermaid the notebook fallback (Decision 1)?** Recommended: yes. It is the option you chose, and the patched build passed its pre-registered rule on the first run.
2. **The `graph` grading rule.** Exact set equality, no partial credit (recommended), or "every expected edge present and none reversed, extra edges allowed"? Exact equality is stricter on a learner who adds a true but unasked edge. The given nodes, a stem that names the one relation asked for, and the dispute path keep that rare.
3. **The role table of Decision 5** (new → worked, learning → completion, gap → draw, mastered → none, disputed → worked)? Recommended: yes, as an initial policy value, with `visual-moments` as the evidence for changing it.
4. **Drawing time.** At most 3 diagrams per lesson, of which at most 2 graph items (1 per concept), and 3 minutes per graph item in a review session (recommended)? This answers the visual note's open question 2 for v1.
5. **Maps of the `requires` graph** (hub, course, a lesson's prerequisite strip). Native SVG, decided when the hub is specified (recommended), or Excalidraw everywhere? This ADR covers lesson diagrams only.
6. **The look.** `roughness` 0, clean lines that fit Calm (recommended), or 1–2, hand-drawn?
7. **Upgrades.** Stay on 0.18.1 until a security advisory or a needed fix, and upgrade only with a new table and a passing harness (recommended)?
8. **`diagram-cost` and the budget.** On 2026-12-06, $43.96 of `live_runs_usd` ($90) is left. `prerequisites-cost` and `principle-pair-cost` ran jointly for $3.26 (undecided and fail; A1 stays off), and the owner chose a `prerequisites-cost` re-run after the draft headroom fix, bounded by $12.74. `diagram-cost` may cost up to $16 (two runs under the $8 cap). Recommended: run `diagram-cost` after the `prerequisites-cost` re-run, so its formula includes the measured `prerequisites` stage and the fixed draft headroom, under its own budget line of $16 from what is left then; until then, diagrams are owner-written only.

## Sources

- docs/research/visual-learning-excalidraw-2026-12.md (2026-12-04): sections 2–7 and the sources they cite (Schroeder et al. 2018, doi:10.1007/s10648-017-9403-9; Fiorella & Mayer 2016, doi:10.1007/s10648-015-9348-9; Renkl & Atkinson 2003, doi:10.1207/S15326985EP3801_3; Kalyuga et al. 2003, doi:10.1207/S15326985EP3801_4; SketchJudge, arXiv 2601.06944; DIAGRAM-FAIL-BENCH, NeurIPS 2026 listing).
- spikes/excalidraw-csp/README.md and RESULT.md (2026-12-04): run 3 (unpatched, FAIL) and patched run 1 (PASS); every measured number above. spikes/excalidraw-csp/patch/excalidraw-patch.ts: the patch table.
- deploy/Caddyfile, site `localhost`: the CSP and the `/assets/*` file-only route. docs/progress.yaml `budget` (2026-12-06); docs/decisions/2026-12-06-owner-confirm-6.md; spikes/prerequisites-cost/RESULT.md.
- ADR-0004, ADR-0005, ADR-0009, ADR-0013, ADR-0039 (A1–A9, B8), ADR-0041, ADR-0043, ADR-0044, ADR-0045, ADR-0046; spec/modules/WEB-RENDER.yaml, WEB-UI.yaml (FR-UI-9, INV-UI-4), WEB-NOTEBOOK.yaml, SRV-LESSON.yaml (FR-LESSON-4), SRV-LEARNER.yaml (FR-LEARNER-2 to -6, -9, -13, -17, -23, INV-LEARNER-3, `event_contract`), SRV-PIPELINE.yaml, SRV-SKILLS.yaml (draft).

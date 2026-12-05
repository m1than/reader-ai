---
id: ADR-0047
title: Visual diagrams — Excalidraw 0.18.1 patched at build time for lesson diagrams and learner canvases (CSP unchanged, Mermaid the notebook fallback), `diagram/v1` written by the model and drawn by code, a machine-graded `graph` answer type, diagram events read by no rule, diagram roles by concept state as a view (amends ADR-0004, ADR-0013, ADR-0041)
status: proposed
date: 2026-12-05
verified_by: "proposed: WEB-DIAGRAM tests — the build plugin fails the build closed on another version, another sha256, an altered anchor, a missing row, a module outside the pinned dist/prod/ and an esm.sh or CSS data: URL in the output; under the production CSP the built app and the built Storybook raise 0 securitypolicyviolation events and make 0 requests to another origin while a lesson diagram is viewed, completed and drawn (WEB-UI INV-UI-4 extended); validateScene refuses link, image, embeddable, iframe, files and oversize scenes at every entry and exit; the hidden tools' shortcuts and the library trigger are inert by keyboard; SRV-LEARNER vectors for `graph` grading (exact set equality, skipped, invalid node ids) and for the role function; a property test that replaying a log with and without diagram_shown and diagram_drawn rows gives the same concept state, statements and routes; a test that graph items never enter the re-check or dispute pool; trace-check green"
revisit_when: "proposed: a CSP violation or a request to another origin is found in the built app on a diagram path; an Excalidraw upgrade is needed (a security advisory against 0.18.1 or a fix the integration needs) and the spike harness does not pass under the new patch table; the visual-moments spike reports 'not shown'; or more than half of 20 or more disputed statements on concepts with graph items cite a graph answer"
supersedes: []
amends: [ADR-0004, ADR-0013, ADR-0041]
---

## Context

The owner (2026-12-04, paraphrased from Russian): a convenient API to Excalidraw, so that the right diagram is in front of the learner at the questions and patterns where they have to think, with visualisation and adaptation to the learner. [docs/research/visual-learning-excalidraw-2026-12.md](../research/visual-learning-excalidraw-2026-12.md) (the *visual note*) checked the idea against the repository, the package and the literature; its section 5.4 lists four decisions that need a proposed ADR, and its open question 3 asks the owner for one.

Evidence the note relies on (its section 3; DOIs there):
- Constructing concept maps beats studying them: g = 0.72 against 0.43 (Schroeder et al. 2018). Learner drawing beats controls in 26 of 28 studies, median d = 0.40 (Fiorella & Mayer 2016), with smaller effects on transfer.
- Worked examples, then fading (Renkl & Atkinson 2003); expertise reversal (Kalyuga et al. 2003).
- Models read hand-drawn diagrams poorly (SketchJudge, 1,015 drawings: "even advanced MLLMs lag significantly behind humans") and generate diagrams that "may render while violating task-critical structural constraints" (DIAGRAM-FAIL-BENCH). Scene JSON gives the drawn graph without vision.

None of these effect sizes is a measurement of the owner (note section 3, caution).

**The CSP spikes** (`spikes/excalidraw-csp/RESULT.md`, $0, each pre-registered and reviewed by deep-reviewer):
- **Unpatched, run 3: FAIL** on the zero-violation rule under the app's exact CSP (`deploy/Caddyfile`, site `localhost`: no `data:`, no `'unsafe-inline'`, no `'unsafe-eval'`, no frames). Four findings:
  - F1: 230 of Excalidraw's 232 font faces carry a hard-coded `https://esm.sh` fallback; 230 blocked requests and about 234 violations per mount, 0 responses;
  - F2: 4 `data:` SVG images at module load;
  - F3: `data:` PNG cursors while editing;
  - F4: "Add to library" in the selection context menu.
- **The owner's choice** (2026-12-04, in the session), of four options (patch the package, add `data:` to `img-src`, accept and document the violations, another canvas): «пропатчить пакет при сборке», patch the package at build time; the CSP stays as it is.
- **Patched build, run 1: PASS** on the rule pre-registered for it, on the first run, in the production build:
  - P1: 0 enforced violations, 0 endpoint reports and 0 CSP console lines in all 5 gated scenarios (run 3: 234–237 events each);
  - P2: 0 requests to another origin in all 8 Excalidraw scenarios;
  - P4: render, drawing, labelling read back from the scene, and PNG export (26,223 B) intact;
  - P7: reproducible, and the build fails closed on a changed anchor, a changed sha256 and the `development` condition (exit 1 each).
- **The patch** is a Vite plugin (`spikes/excalidraw-csp/patch/excalidraw-patch.ts`, build only, `load` hook). It applies 9 rows, declared as data, to 3 files of `dist/prod/` pinned by sha256: it drops the esm.sh fallback, turns 4 module `data:` images and 7 CSS `data:` URLs into 7 emitted same-origin assets (3,027 B), replaces three cursors with CSS `crosshair` or nothing, and removes "Add to library" and "Copy to clipboard as SVG" from the context menus.
- **What the patch does not do** (measured):
  - a hostile scene still keeps a `link` and renders an `iframe` element as a sandboxed `srcdoc` frame, so a scene validator is the only line against those elements;
  - `exportToSvg` still raises 9 `style-src-attr` violations and 1 `unsafe-eval` violation;
  - `vite dev`, Storybook dev and Vitest stay unpatched.
- **Open after the patch** (the result reviewer's probe, not the harness): `f` creates a frame (a hidden tool answers its shortcut); the hidden library trigger keeps keyboard focus; Cmd+K adds a link to another origin inside a session; view mode keeps its menus.
- **Bundle**, gzip level 9: lazy JS 358,747 B, its CSS 21,724 B; 83 dynamic chunks, 1,358,000 B, load only when used.

**Constraints already decided:**
- ADR-0013's rendering matrix lists Mermaid (`securityLevel: strict`) for diagrams. WEB-RENDER defers Mermaid to stage 4b and never creates an SVG blob: a top-level SVG blob URL runs script in the app origin.
- ADR-0041 (accepted): only counted, machine-graded, first-attempt `check` answers move concept state; no model decides mastery; `detail` is never model-written; adaptation is route-only (C1); route actions are suspended while a concept is `disputed`. Review sessions hold at most 10 items, counted at 1 minute each, and re-checks are capped at 5 a session.
- ADR-0043 (accepted): a review session is its own session; every session serves its due re-checks first, then review items; `served_as` is set by the server.
- ADR-0044 (accepted): runtime moves select G2-approved items and write `serve` rows. Its Decision 3 lists "diagram role by state" as not catalogued, waiting for this ADR.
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
| Grading a drawing | **G1. A machine-graded `graph` answer: the drawn edge set against the key** | Counts toward state like any check item; replayable; 0 model calls | Free-text labels are not graded; synonyms need the given node palette |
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
- **Accepting a scene.** Every scene the app accepts or emits passes a validator, `validateScene`. It refuses `link` on any element, the `image`, `embeddable`, `iframe` and `magicframe` element types, a non-empty `files` map, and oversize scenes. It runs on every scene served to the component, pasted, imported or dropped, and before any scene is stored. Under this CSP it is the only line against `iframe` elements (measured). Inside a session, link creation is guarded too: the link UI and its shortcut are disabled, and element links are neutralised on render.
- **Scope.** Lesson diagrams (Decision 2) and learner canvases (Decisions 3 and 5). Hub and course maps are not decided here (open question 5).
- **Loading.** The canvas loads lazily, only on a lesson that has a diagram. Fonts are served from a path under `/assets/`, where a miss is a 404, never the SPA's `index.html` (the Caddyfile already serves `/assets/*` as files only).
- **Mermaid stays.** ADR-0013's Mermaid renderer stays for Mermaid blocks in lesson markdown. Each diagram also carries a Mermaid block generated by code, so the `.ipynb` stays readable in Jupyter and VS Code (ADR-0004); the app renders the diagram from its metadata and does not render that fallback block a second time.
- **Fallback.** When the canvas chunk fails to load, the app shows the diagram's text equivalent.

**2. `diagram/v1`: the model never draws.** A diagram is a small JSON spec in cell metadata (`reader.diagram`, an ADR-0004 amendment), validated by a JSON Schema in SRV-LESSON:
- `id`; `layout` ∈ {`flow-lr`, `tree`, `layers`, `cycle`, `sequence`}; `concept`, the one `con:` id the diagram is about, or none;
- `nodes`: 2–12 (*chosen*), each `{id, label ≤ 60 characters, concept?, cite?}`;
- `edges`: 1–16 (*chosen*), each `{from, to, rel, label ≤ 40 characters?, cite?}`, with `rel` ∈ {`requires`, `causes`, `part_of`, `produces`, `flows_to`, `contrasts`};
- `blank`: the node and edge ids a completion view hides.

The schema has no URL, markup or coordinate field, so injected text can at most produce a wrong label.

Code turns a spec into Excalidraw elements: a layered layout, `convertToExcalidrawElements` with the spec's own ids, and provenance in `customData`. Code also writes the text equivalent ("A → requires → B" lines in the course language) and the Mermaid fallback.

**Where specs come from:**
- **Code-derived diagrams, $0.** A lesson's `teaches` and their G2-approved `requires` edges (SRV-KB) give a dependencies diagram. It is a view of approved data and writes no revision.
- **Drafter-written diagrams.** They are compile-time content approved at G2 (ADR-0044's diagram slots, `proposed`). Each edge whose `rel` is not `requires` becomes a templated claim with its citation, fact-checked one verdict per claim. They are enabled only after the visual note's `diagram-cost` spike passes its pre-registered rule (note section 7.2, written before it runs, as ADR-0039 A6 requires).

**3. The `graph` answer type (amends ADR-0041 Decision 1).** A fifth answer type, machine-graded: `{type: graph, nodes, edges}`.
- **Key.** `nodes` are 2–12 given nodes `{id, label}`; `edges` are 1–16 ordered pairs `[from, to]` of given node ids, with no self-loop and no duplicate. The UI hides the key until the attempt, as it hides every key (ADR-0041 Decision 1), then shows the reference diagram with the difference.
- **The item.** It is a `check` item and names exactly one concept, like every graded item. A graph item cannot carry a symmetric relation: rules refuse an item whose reference diagram has a `contrasts` edge.
- **The response.** A set of ordered pairs of given node ids. The canvas produces it by reading the scene: a shape bound to a given node is that node, and an arrow bound at both ends is an edge. The keyboard form ("A — relation — B" picked from the given nodes) produces the same set. Unbound arrows, free text and new shapes are not edges; the UI counts them and asks the learner to connect or remove them before submitting. The server refuses a pair that names an unknown node, a self-loop, or more than 32 pairs (*chosen*).
- **The grading rule** (*chosen*, open question 2). The server grades. The outcome is `correct` iff the submitted set equals the key set: every expected edge present in its direction, none reversed, none extra. An empty or absent response is `skipped`. There is no partial credit, because ADR-0041's outcomes are binary. The server writes the counts of missing, reversed and extra edges into `detail`, which no rule reads.
- **Counting.** A graph answer counts like any machine-graded `check` answer (ADR-0041 Decision 3, first attempt per item and session).
- **Graph items stay out of the re-check and dispute pools** (amends ADR-0041 Decision 3). The re-check and dispute item of a concept is its least recently answered machine-graded check item that is not a `graph` item. Re-check slots are budgeted at 1 minute, and the cap of 5 is already saturated on 96% of simulated days.
- **ADR-0041's "at least 2 machine-graded check items per taught concept"** counts non-graph items only, so every concept stays re-checkable.
- **Limits.** At most 2 graph items per lesson (*chosen*). They are inside the check cell's cap of 20.

**4. Draw-it moments in review sessions (amends ADR-0041 Decision 6 (a)).** A gap concept's graph items join the review pool with its check and recall items (ADR-0043: `served_as = review`).
- **Budget.** They take places in the review session's **10-item budget**, never a re-check slot.
- **Minutes.** A graph item counts as 3 minutes (*chosen*, open question 4) against the course's `minutes_per_day`, where other items count 1. A session that cannot fit a graph item serves the next item that fits.

**5. Diagram roles by concept state, a view (amends ADR-0041 Decision 6).** A diagram attached to a cell (not a graph item) is shown in one of four roles, chosen by a pure function of its `concept`'s state:

| State | Role | What the learner sees |
| --- | --- | --- |
| `new` | worked | The full diagram, locked |
| `learning` | completion | The diagram with `blank` labels and edges hidden; the learner fills them in, then sees the reference |
| `gap` | draw | The given nodes; the learner draws the edges, then sees the reference and the difference |
| `mastered` | none | A collapsed "Show diagram" control; opening it shows the worked view (expertise reversal) |
| `disputed`, or no learner state | worked | Role adaptation is suspended |

- **Policy.** The table is a policy value in `rules.yaml` (A5). A diagram with no `concept` is always worked.
- **When the role is fixed.** The server computes the role from the state replayed up to the session's `session_start` row and serves it with the pinned revision, so a role does not change inside a session and can be recomputed from the log.
- **What a role is not.** A role is a view: it writes no revision, no `learner_routes` row and no `serve` row, and it is not a move. So it is not a `skills.yaml` row; this settles ADR-0044 Decision 3, row 8.
- **Not graded.** Completion and draw views of a cell diagram are not graded and never counted; only graph items are.
- **Before SRV-LEARNER exists,** every learner gets the worked role.

**6. Diagram events, read by no rule (amends ADR-0041 Decision 2).** Two kinds join `learner_events`:
- **`diagram_shown`.** The client posts it when a diagram's view is first displayed in a session. The server copies the learner, lesson, revision, cell and concept from the pinned revision and sets `diagram_role` itself; the client never supplies the role.
- **`diagram_drawn`.** The client posts it when the learner submits a completion or draw view: the edge pairs, as for a graph answer, and the counts of unbound arrows and free text in `detail.client`. The server checks the node ids and writes the counts of missing, reversed and extra edges into `detail`.
- **One per session.** Each kind has a server-derived id from (learner, session, diagram, kind), written with insert-or-ignore, so it occurs at most once per diagram per session.
- **Read by no rule.** Neither kind changes concept state, enters a statement's evidence or drives a route. Like time, they serve reports and the visual note's `visual-moments` spike, whose design needs its own pre-registration (this ADR does not decide it).
- **Privacy.** They follow ADR-0041's privacy, export and deletion rules unchanged: learner data, never in a span or a log.
- **No scene leaves the browser in v1.** Learner scenes are not stored on the server; the event carries the edge pairs only. A later change that stores scenes validates them on the server as well.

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
  - Self-hosting means up to 234 woff2 files (13 MB) in the image, unless the families are restricted.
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
| ADR-0013 | Rendering matrix, row "Diagrams" | Mermaid, `securityLevel: strict` | Lesson diagrams and learner canvases: Excalidraw 0.18.1, pinned, patched at build time by a fail-closed plugin, lazy, CSP unchanged, `validateScene` on every entry and exit, no `exportToSvg`. Mermaid blocks in markdown: Mermaid as before; it is also the notebook fallback of every diagram | Decision 1; the owner's choice of 2026-12-04 |
| ADR-0004 | Cell kinds and metadata | Kinds and metadata as ADR-0041 and ADR-0044 left them | Cells may carry `reader.diagram` (`diagram/v1`) with a code-generated Mermaid fallback block in their source; check items may have `answer.type: graph` | Decisions 2, 3 |
| ADR-0041 | Decision 1, answer types | `choice`, `number`, `exact` (machine-graded), `self` | Plus `graph` (machine-graded, exact edge-set equality); at most 2 per lesson; inside the cap of 20; not counted toward the 2 required items per taught concept | Decision 3 |
| ADR-0041 | Decision 2, event kinds | `answer`, `recall_rating`, `lab_run`, `dispute`, `decline`, `session_start`, `session_end` (plus ADR-0043's `serve`) | Plus `diagram_shown` and `diagram_drawn`, server-derived ids, `diagram_role` set by the server; read by no rule | Decision 6 |
| ADR-0041 | Decision 3, re-checks and disputes | The concept's least recently answered machine-graded check item | The same, excluding `graph` items | Decision 3 |
| ADR-0041 | Decision 6, route adaptation | Two route actions (ADR-0044 adds runtime moves) | Plus diagram roles, a view by concept state that writes nothing and is suspended while `disputed`; review sessions may serve graph items within the 10-item budget at 3 minutes each | Decisions 4, 5 |
| ADR-0041 | Consequences, Forbidden | Its list, with ADR-0043's and ADR-0044's additions | Plus this ADR's seven items | Consequences |

Whatever the table does not name stays in force (A2). This ADR adds one pointer line each to ADR-0004, ADR-0013 and ADR-0041 (A3).

## Rework (A8)

| Order | Artifact | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | WEB-DIAGRAM (new, `status: draft` in this change) | The build plugin and its tests (moved from the spike, with the result review's hardening), `diagram/v1` conversion, text equivalent, `validateScene`, `fromScene`, the lazy canvas with the hidden UI and inert shortcuts, the link guard, the views of Decision 5, the keyboard form, the stories | 900–1,500 | none |
| 2 | WEB-UI | INV-UI-4 also covers a lesson with a diagram in each view and a graph item; the Storybook build uses the plugin; FR-UI-9's `data:` scan also covers the patched chunks | 20–60 | INV-UI-4, FR-UI-9 |
| 3 | SRV-LESSON (with V.lesson-graded-cells) | `cell.schema.json`: `reader.diagram`, `answer.type: graph` with its key bounds | 60–150 | VEC-LESSON-1 |
| 4 | SRV-LEARNER (draft, with ADR-0043 and ADR-0044) | `answer_type` `graph` and its grading; pool exclusion; review minutes; the role function and `rules.yaml` table; `diagram_shown`, `diagram_drawn` | 150–300 | none (draft) |
| 5 | SRV-PIPELINE (complex area; deep-reviewer approval) | Rules on `diagram/v1` and graph items (bounds, ids, no `contrasts` in a graph item, at most 2 per lesson, required items counted without graph items); the Mermaid fallback by code; drafter-written diagrams only after `diagram-cost` | 100–250 | FR-PIPELINE-24 (rules); VEC-PIPELINE-7 (rule cases) |
| 6 | WEB-NOTEBOOK | The diagram slot in cells; the graph answer control; skipping the fallback block | 80–200 | WEB-NOTEBOOK's answer-control requirements once ADR-0041's revision adds them |
| 7 | SRV-SKILLS (draft) | Its note "Diagram roles by concept state: a future catalogue row" becomes "not a catalogue row (ADR-0047 Decision 5)" | 1 | none (draft) |
| 8 | docs/roadmap.md, docs/progress.yaml | One sentence in the WEB-RENDER row (A4); an owner task to accept this ADR; WEB-DIAGRAM gated on it | 1 + tasks | none |

## Open questions

Each has the agent's recommended answer.

1. **Accept Excalidraw 0.18.1, patched at build time by the fail-closed plugin, CSP unchanged, Mermaid the notebook fallback (Decision 1)?** Recommended: yes. It is the option you chose, and the patched build passed its pre-registered rule on the first run.
2. **The `graph` grading rule.** Exact set equality, no partial credit (recommended), or "every expected edge present and none reversed, extra edges allowed"? Exact equality is stricter on a learner who adds a true but unasked edge. The given node palette and a stem that says "draw the direct relations" keep that rare, and an ambiguous key can be disputed.
3. **The role table of Decision 5** (new → worked, learning → completion, gap → draw, mastered → none, disputed → worked)? Recommended: yes, as an initial policy value, with `visual-moments` as the evidence for changing it.
4. **Drawing time.** At most 2 graph items per lesson, and 3 minutes each in a review session (recommended)? This answers the visual note's open question 2 for v1: about 6 minutes of drawing at most per lesson, out of the 60-minute day.
5. **Hub and course maps.** Native SVG, decided separately when the hub is specified (recommended), or Excalidraw everywhere? This ADR covers lessons only.
6. **The look.** `roughness` 0, clean lines that fit Calm (recommended), or 1–2, hand-drawn?
7. **Upgrades.** Stay on 0.18.1 until a security advisory or a needed fix, and upgrade only with a new table and a passing harness (recommended)?

## Sources

- docs/research/visual-learning-excalidraw-2026-12.md (2026-12-04): sections 2–7 and the sources they cite (Schroeder et al. 2018, doi:10.1007/s10648-017-9403-9; Fiorella & Mayer 2016, doi:10.1007/s10648-015-9348-9; Renkl & Atkinson 2003, doi:10.1207/S15326985EP3801_3; Kalyuga et al. 2003, doi:10.1207/S15326985EP3801_4; SketchJudge, arXiv 2601.06944; DIAGRAM-FAIL-BENCH, NeurIPS 2026 listing).
- spikes/excalidraw-csp/README.md and RESULT.md (2026-12-04): run 3 (unpatched, FAIL) and patched run 1 (PASS); every measured number above. spikes/excalidraw-csp/patch/excalidraw-patch.ts: the patch table.
- deploy/Caddyfile, site `localhost`: the CSP and the `/assets/*` file-only route.
- ADR-0004, ADR-0013, ADR-0039 (A1–A9, B8), ADR-0041, ADR-0043, ADR-0044, ADR-0045; spec/modules/WEB-RENDER.yaml, WEB-UI.yaml (FR-UI-9, INV-UI-4), WEB-NOTEBOOK.yaml, SRV-LEARNER.yaml (draft, FR-LEARNER-23), SRV-SKILLS.yaml (draft).

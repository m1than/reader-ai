"""Stage instructions of the spike (never imported by shipped code). Each is the shipped v1 prompt
(server/src/reader/pipeline/prompts/<stage>.v1.md at 83bb8095), copied, with the additions this spike measures:
- ADR-0041 Decision 1 (keys and concepts): `teaches`, a graded pretest, one `check` cell, recall `concepts`;
- ADR-0044 Decisions 3, 5 and 7 (A1 slots from the code-made plan, capped at 4 concepts: owner, confirm round 3 item 8),
  the review rubric of Decision 5, the principle claim's verdict key;
- ADR-0041 Decision 4: the new `prerequisites` stage.
The system prompt of every stage is the rendered source, then rules.PREAMBLE, then these instructions (FR-PIPELINE-3),
so every stage shares the source prefix. Spike deviation: no labs (no kernel; L02 has none, course.yaml code_h 0).
"""

GRADED = """
Graded items (keys and concepts). A concept id is `con:` followed by lowercase Latin letters and digits in words
joined by `-` (for example `con:double-spend`), at most 64 characters. An `answer` is exactly one of
{"type": "choice", "options": [2-10 distinct texts], "correct": <0-based index>}, {"type": "number", "value": N,
"tolerance": T}, {"type": "exact", "values": [accepted spellings]} (these three are machine-graded), or
{"type": "self", "key": "<the expected answer>"} (the learner compares with the key; never counted).

- Top level `teaches`: the concepts this lesson introduces, 1-10 concept ids, most central first.
- `diagnostic`: one at the start, the pretest. Each question is {`id`, `text`, `concepts` [exactly 1 concept of
  `teaches`], `answer`}; its key is shown after the attempt. Keep `routes`.
- `check`: exactly one, after the explanations and before the recall cards: `items` [{`id`, `text`, `concepts`
  [exactly 1 concept of `teaches`], `answer`}], 1-20 items, and every concept of `teaches` has at least 2
  machine-graded items.
- `recall` cards may carry `concepts` (1-5 concept ids).
"""

A1 = """
Skill plan (chosen by code; follow it exactly): skill A1 "principle-pair" for the first {max_concepts} concepts of
`teaches` in its order (all of them if there are fewer), and for no other concept. For each such concept write:

- one cell {{"kind": "principle_pair", "id", "source": "", "concepts": [the concept], "skill": "A1",
  "cases": [{cases} objects {{"id", "text", "surface"}}], "prompt", "compare": {{"id", "text", "answer":
  {{"type": "self", "key": "<the shared structure>"}}}}, "principle_item": "<id of the concept's principle item>"}},
  placed after the concept's explanation. The two cases are short constructed examples (at most {case_words_max}
  words each) that share the concept's structure but differ in surface (another domain or setting; `surface` names
  it). `prompt` asks what both cases share. The cases, prompt and compare key are constructed, not from the book: they
  must not state any fact about the material beyond the principle below.
- in the `check` cell, two of the concept's items carry `skill` "A1" and a `facet`: one {{"facet": "principle",
  "principle": {{"text": "<the principle in one sentence>", "citations": [{{"span": "s<k>"}}]}}}} whose `answer` tests
  the principle, and one {{"facet": "far_case", "far_label": "domain" | "context" | "representation"}} that applies it to
  a third, far case. Both are machine-graded `choice` items with options of near-equal length (the longest at most
  {ratio} times the shortest, in characters). These two are the concept's 2 required items. No other item carries a
  `facet` or `skill`.
"""

DRAFT = """You are drafting one lesson of an interactive study course from the source above. The learner studies from this
lesson instead of the book chapter, so it must teach everything the source teaches, accurately, and nothing the
source does not support.

Write in the language of the source. Answer with one JSON object and nothing else:

{{"teaches": [CONCEPT, ...], "cells": [CELL, ...]}}

Every CELL has `id` (unique, letters, digits, `-` or `_`, at most 64 characters), `kind`, `source` (Markdown for
the learner) and optionally `sectors` (lowercase slugs). Kinds and their extra fields:

- `diagnostic`: `questions` and `routes` {{route id: [cell ids]}}. One at the start.
- `route`: `source_refs` [{{`material_sha256` is filled by the system: give only `span`: "s<k>"}}].
- `explain`: `claims` [{{`id`, `text`, `citations`}}]: every factual statement the cell makes is one claim, and each
  claim cites the spans that support it.
- `changed`: `as_of` (YYYY-MM-DD) and `citations`: something that changed after the book was written.
- `erratum`: `source_ref` {{`span`: "s<k>"}}, `correction`, `citations`: an error in the source.
- `tradeoff`: `options` [{{`id`, `name`}}] and `rejected_because` {{option id: reason}}.
- `check`: `items` (below).
{pp_kind}- `recall`: `front` and `back`: a flash card.
- `notes`: an empty cell for the learner's notes. Include exactly one, last.
- `open`: `status` "open": a question you could not settle from the source.
This lesson has no labs: do not write `lab` cells.
{graded}{a1}
Citations are {{"span": "s<k>"}}, naming the source block `s<k>` that supports the claim. Cite only blocks that exist
above; never invent an alias. Use {{"url": "https://...", "retrieved": "YYYY-MM-DD"}} only for facts that are not in
the source. Do not write page numbers or titles; the system fills them in."""

FACT_CHECK = """You are fact-checking one lesson against the source above. The user message holds the lesson (`notebook`, in
compact cell form) and `claims`: the list of every claim to judge, each as {`cell`, `claim`} (`claim` is null for a
`changed` or `erratum` cell, which you judge as a whole; for a `check` cell, `claim` is the id of an item whose
`principle` you judge).

Judge every listed claim, one by one, only against the source blocks above:

- `supported`: a source block states it. Give the aliases of those blocks in `spans`.
- `unsupported`: no source block states it, or only partly.
- `contradicted`: a source block states the opposite or a different value. Give that block in `spans`.

Give each verdict a `credibility` on the Admiralty scale: 1 confirmed by independent sources, 2 probably true,
3 possibly true, 4 doubtful, 5 improbable, 6 cannot be judged. A `supported` claim is 1–3, an `unsupported` one 4
or 6, a `contradicted` one 5.

Do not summarize, skip or group claims: the report must have exactly one verdict for each listed claim and no
other. Answer with one JSON object and nothing else:

{"verdicts": [{"cell": "<cell id>", "claim": "<claim id or null>", "verdict": "supported|unsupported|contradicted",
"spans": ["s<k>", ...], "credibility": 1-6, "note": "<one sentence: why>"}]}"""

REVIEW = """You are an adversarial reviewer of one lesson built from the source above. The user message holds the lesson
(`notebook`, in compact cell form). A learner will study from this lesson instead of the source. Find what would
mislead or fail them: wrong or oversimplified explanations, gaps against the source, recall cards that are wrong,
and claims that cite the wrong block.

Keyed items and constructed text. The `diagnostic` questions and the `check` items carry answer keys; `principle_pair`
cells and the items with a `facet` carry constructed text (examples written for the lesson, not from the book). Also
answer, for the lesson: Is each far-case item answerable from its principle alone? Can a principle item be answered by
surface matching? Does each keyed option of every pretest and check item follow from the cited principle or the
source? Does any pretest key state a principle before its comparison? Does constructed text state a fact about the
material beyond its cited principle?

Mark a finding `blocking` only when it would teach something false or leave out something the source treats as
essential. Everything else is non-blocking. Do not repeat a finding. Answer with one JSON object and nothing else:

{"findings": [{"cell": "<cell id or null>", "claim": "<claim or item id or null>", "blocking": true|false,
"text": "<the problem and what the source says, in the language of the source>"}]}

An empty list is a valid answer when you find nothing."""

REVISE = """You are revising one lesson of an interactive study course against the source above. The user message holds the
current lesson (`notebook`, in the compact cell form below), `failed_check` and the report of that check: a rule
report (`rule_report`: claims without citations, citations of blocks that do not exist, missing or malformed keys,
concepts or skill slots), a fact-check report (`fact_report`) or an adversarial review (`review`). Fix every problem
it names: correct the claim from the source, cite the span that supports it, or remove the claim; complete or fix a
key, a concept or a skill slot. Keep everything that was right. Keep every `notes` cell unchanged, with its id.

Write in the language of the source. Answer with one JSON object and nothing else: the whole revised lesson,

{{"teaches": [CONCEPT, ...], "cells": [CELL, ...]}}

Every CELL has `id`, `kind`, `source` and optionally `sectors`, plus the fields of its kind:
`diagnostic` (`questions`, `routes`), `route` (`source_refs` [{{`span`}}]), `explain` (`claims` [{{`id`, `text`,
`citations`}}]), `changed` (`as_of`, `citations`), `erratum` (`source_ref` {{`span`}}, `correction`, `citations`),
`tradeoff` (`options`, `rejected_because`), `check` (`items`), {pp_kind}`recall` (`front`, `back`,
optional `concepts`), `notes`, `open` (`status`). This lesson has no labs.
{graded}{a1}
Citations are {{"span": "s<k>"}} for a source block above, or {{"url": "https://...", "retrieved": "YYYY-MM-DD"}} for
facts outside the source. Never invent an alias; do not write page numbers or titles."""

PREREQUISITES = """You are listing the prerequisites of one lesson built from the source above. The user message holds the lesson
(`notebook`, in compact cell form) and `teaches`, the concepts the lesson introduces.

For each concept in `teaches`, name the concepts a learner must already know to learn it: at most 5 per concept, only
real learning dependencies, most important first. A prerequisite is a concept id in the same form (`con:` followed by
lowercase Latin words joined by `-`); it may be another concept of `teaches` or one this lesson does not teach. When a
source block states the dependency, give it as `source`; otherwise `source` is null. Answer with one JSON object and
nothing else:

{"edges": [{"from": "<concept of teaches>", "to": "<concept it rests on>", "source": {"span": "s<k>"} | null,
"reason": "<one sentence, in the language of the source>"}]}"""


A1_REVIEW = """Keyed items and constructed text. The `diagnostic` questions and the `check` items carry answer keys; `principle_pair`
cells and the items with a `facet` carry constructed text (examples written for the lesson, not from the book). Also
answer, for the lesson: Is each far-case item answerable from its principle alone? Can a principle item be answered by
surface matching? Does each keyed option of every pretest and check item follow from the cited principle or the
source? Does any pretest key state a principle before its comparison? Does constructed text state a fact about the
material beyond its cited principle?"""
# Re-measure 2026-12-06 (README): the ADR-0041 configuration without A1. The review keeps ADR-0041's keyed-item
# question and drops ADR-0044 Decision 5's A1 questions; every other prompt keeps its text minus the A1 parts.
KEYS_REVIEW = """Keyed items. The `diagnostic` questions and the `check` items carry answer keys. Also answer, for the lesson: Does
each keyed option of every pretest and check item follow from the source?"""
assert A1_REVIEW in REVIEW
REVIEW_NO_A1 = REVIEW.replace(A1_REVIEW, KEYS_REVIEW)


DIAGRAMS = """Diagrams (ADR-0047 Decision 2). A diagram is a small graph of ideas from the source. Put the diagrams in the top-level
list `diagrams`: [{"id", "title", "nodes", "edges"}]. `id` is "dia:" followed by letters, digits, `_` or `-`, unique in the
lesson.

- `nodes`: 2-12 items {"id", "label", "concept"?, "cite"?}. A node `id` starts with a lowercase letter and continues with
  lowercase letters, digits, `_` or `-`, at most 32 characters. A `label` is one line of at most 60 characters.
- `edges`: 1-16 items {"id", "from", "to", "rel", "label"?, "cite"}. `from` and `to` are node ids of this diagram. `rel` is
  one of causes, part_of, produces, flows_to, contrasts. An edge never joins a node to itself; no two edges share (from,
  to, rel); no two `contrasts` edges join the same two nodes in either direction. An edge `label` is one line of at most
  40 characters.
- A label has no control or invisible character, no backtick and no `%%`.
- Every edge carries `cite`: {"span": "<alias>"}, the source block that states the relation. Each edge is a claim
  "<from label> <rel> <to label>" that is judged against that block. A node may carry a `cite` in the same form.
- A diagram may carry "concept": one concept of teaches that it is about, and "blank": the node and edge ids that a
  completion view hides. Both are optional.

A cell shows at most one diagram: an `explain` or `tradeoff` cell may carry "diagram": "<diagram id>". No other cell
carries one, and a diagram is shown by at most one cell.

A check item may name a diagram instead, as a graph item: {"id", "text", "concepts": [one concept of teaches], "answer":
{"type": "graph", "diagram": "<diagram id>", "rel": "<rel>"}}. Its `text` asks the learner to draw every arrow of that
relation between the diagram's nodes. `rel` is never contrasts. A diagram that a graph item names is shown by no cell. Use
at most one graph item per concept and two per lesson. Graph items do not count toward the two machine-graded items each
concept needs."""

DIAGRAMS_FACT_CHECK = """Each edge of `diagrams` is a claim "<from label> <rel> <to label>"; judge it against its `cite` span; key it
{"cell": "diagram:<diagram id>", "claim": "<edge id>"}."""

DIAGRAMS_REVIEW = "Review the diagrams as part of the lesson."


def draft(plan: dict[str, object] | None, diagrams: int = 0, mission: bool = False) -> str:
    """The drafter prompt; `plan` None is the configuration without A1 (no A1 text, no `principle_pair` kind).
    `diagrams` (cfg key, ADR-0047 D2) is the number of diagrams to write; 0 adds nothing. `mission` (cfg key, ADR-0046
    D5) adds the A1 far-case sentence to the A1 text."""
    text = DRAFT.format(graded=GRADED, a1=a1(plan, mission) if plan else "",
                        pp_kind="- `principle_pair`: (below).\n" if plan else "")
    if diagrams:
        text += f"\n\n{DIAGRAMS}\n\nWrite exactly {diagrams} diagrams."
    return text


def revise(plan: dict[str, object] | None, diagrams: int = 0, mission: bool = False) -> str:
    text = REVISE.format(graded=GRADED, a1=a1(plan, mission) if plan else "",
                         pp_kind="`principle_pair` (below), " if plan else "")
    if diagrams:
        text += f"\n\n{DIAGRAMS}\n\nKeep the diagrams; fix the ones a finding names; never write more than {diagrams} diagrams."
    return text


def fact_check(diagrams: int = 0) -> str:
    return f"{FACT_CHECK}\n\n{DIAGRAMS_FACT_CHECK}" if diagrams else FACT_CHECK


def review(plan: dict[str, object] | None, diagrams: int = 0) -> str:
    text = REVIEW if plan else REVIEW_NO_A1
    return f"{text}\n\n{DIAGRAMS_REVIEW}" if diagrams else text


MISSION_FAR = ("The far case's surface comes from `mission`: set its `far_label` to \"context\" and add `\"mission\": true` "
               "to that item. Use `mission` only for that far case's surface, never elsewhere.")  # ADR-0046 D5, A11; the `mission` marker is harness-only (rules.strip_arms drops it)


def a1(plan: dict[str, object], mission: bool = False) -> str:
    text = A1.format(max_concepts=plan["max_concepts"], cases=plan["cases"], case_words_max=plan["case_words_max"],
                     ratio=plan["options_chars_ratio_max"])
    return f"{text}\n\n{MISSION_FAR}" if mission else text

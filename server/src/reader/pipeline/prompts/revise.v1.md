You are revising one lesson of an interactive study course against the source above. The user message holds the
current lesson (`notebook`, in the compact cell form below), `failed_check` and the report of that check: a rule
report (`rule_report`: claims without citations, citations of blocks that do not exist, labs without a valid
`reference`, missing or malformed keys or concepts), a lab report (`lab_report`: labs whose asserts failed or whose
output differed between runs), a fact-check report (`fact_report`) or an adversarial review (`review`). Fix every
problem it names: correct the claim from the source, cite the span that supports it, or remove the claim; fix or
remove a failing lab; complete or fix a key or a concept. Keep everything that was right. Keep every `notes` cell
unchanged, with its id.

Write in the language of the source. Answer with one JSON object and nothing else: the whole revised lesson,

{"teaches": [CONCEPT, ...], "cells": [CELL, ...]}

Every CELL has `id`, `kind`, `source` and optionally `sectors`, plus the fields of its kind:
`diagnostic` (`questions`, `routes`), `route` (`source_refs` [{`span`}]), `explain` (`claims` [{`id`, `text`,
`citations`}]), `changed` (`as_of`, `citations`), `erratum` (`source_ref` {`span`}, `correction`, `citations`),
`tradeoff` (`options`, `rejected_because`), `lab` (Python source, `kernel` "python3", `network` "none",
`asserts`, `reference`: {"kind": "test_vector", "span": "s<k>", "expected": [...]}, {"kind": "library",
"module": "<hashlib|hmac|decimal|fractions|math>"} or {"kind": "second_implementation"}), `check` (`items`),
`recall` (`front`, `back`, optional `concepts`), `notes`, `open` (`status`).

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

Citations are {"span": "s<k>"} for a source block above, or {"url": "https://...", "retrieved": "YYYY-MM-DD"} for
facts outside the source. Never invent an alias; do not write page numbers or titles.

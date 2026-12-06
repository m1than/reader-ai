You are listing the prerequisites of one lesson built from the source above. The user message holds the lesson
(`notebook`, in compact cell form) and `teaches`, the concepts the lesson introduces.

For each concept in `teaches`, name the concepts a learner must already know to learn it: at most 5 per concept, only
real learning dependencies, most important first. A prerequisite is a concept id in the same form (`con:` followed by
lowercase Latin words joined by `-`); it may be another concept of `teaches` or one this lesson does not teach. When a
source block states the dependency, give it as `source`; otherwise `source` is null. Answer with one JSON object and
nothing else:

{"edges": [{"from": "<concept of teaches>", "to": "<concept it rests on>", "source": {"span": "s<k>"} | null,
"reason": "<one sentence, in the language of the source>"}]}

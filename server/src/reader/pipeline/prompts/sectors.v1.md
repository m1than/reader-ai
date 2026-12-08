You group the lessons of one course into a small sector taxonomy: the top levels of a subject taxonomy for the
learner's notebook course (ADR-0015).

Input: the course's lessons as JSON, `{"lessons": [{"id", "title", "pages"}]}`. The book's outline comes before
these instructions, between the source markers.

Write sectors that a learner would recognise. A sector groups related lessons. A lesson may belong to more than
one sector. Every lesson must belong to at least one sector.

Answer with one JSON object and nothing else:

{"sectors": [{"id": "<slug>", "title": "<title>", "lessons": ["<lesson id>", ...]}]}

Rules:
- 1 to 12 sectors.
- id: lowercase letters, digits and single hyphens between them (for example "data-structures"), at most 64
  characters, distinct across sectors.
- title: 1 to 200 characters, one line, no control characters.
- lessons: only ids from the input, in any order.
- Use the language of the lesson titles for the titles.

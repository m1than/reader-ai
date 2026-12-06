# Spike mermaid-fallback — does Mermaid parse SRV-LESSON's fallback block, and do notebook tools render it?

Run 2026-12-07 by the agent (task V.diagram-server), $0. Question from ADR-0047 Decision 2 and Rework row 3 ("one
parse by Mermaid itself; whether Jupyter and VS Code render the fence"), raised as blocking by deep-reviewer round 1
on SRV-LESSON `diagram_revision`.

## How

- `parse.mjs` loads `mermaid` 11.17.2 under `jsdom` 29.1.1 (Node 22.22.1), calls `mermaid.parse(text)` and reads the
  flowchart database (`getVertices`, `getEdges`) for each case in `cases.json`. No rendering, no network at run time.
  Reproduce: `npm install && node parse.mjs cases.json` in this directory (node_modules is not committed).
- The rendering question was answered from source code (no GUI run): JupyterLab `packages/mermaid/src/markdown.ts`
  and `packages/markedparser-extension/src/index.ts`, marked's `Tokenizer.fences`, VS Code's notebook Markdown
  renderer, and `mjbvz/vscode-markdown-mermaid` `src/shared-md-mermaid/index.ts` (read 2026-12-07 on their default
  branches).

## Results

| Case | Parsed | Nodes as Mermaid holds them | Edges |
| --- | --- | --- | --- |
| golden (SRV-LESSON VEC-LESSON-5's block) | yes | 3; `#quot;`, `#35;`, `#lt;`, `#gt;`, `#amp;` kept as entity placeholders (decoded at render) | 2 `arrow_point` (`-->`) and 1 `arrow_open` (`---`), texts `causes: pulls ahead`, `flows_to`, `contrasts` |
| reserved words `end`, `graph` as quoted labels | yes | `end`, `graph` | as written |
| `style:C#35; x` | yes, **mangled** | `style:C#35 x` (the `;` is eaten by Mermaid's style pre-pass) | — |
| `style#58;C#35; x` (colon encoded) | yes | placeholders for `:` and `#`, nothing eaten | the same in an edge text |
| `1. First`, `- dash` | yes | as written | — |
| brackets, pipes, `;` inside quotes | yes | as written | `causes: a|b` |
| an unescaped `"` inside a label | yes, **silently wrong** | `a b` | — |

What this means for FR-LESSON-36:
- The block format parses with the generated ids `n1…`, quoted labels and `|"…"|` edge texts; `-->` and `---` give the
  directed and the `contrasts` arrow kinds.
- Escaping is needed (an unescaped quote mis-parses without an error), and `:` must be escaped too (`#58;`), or a
  label holding `style`, `:`, `#` and `;` loses a character. The revision escapes `#`, `"`, `<`, `>`, `&` and `:`.

Rendering in notebook tools (from source, not run):
- **JupyterLab 4: no.** Its Mermaid extension registers `languages = ['mermaid']`, and the Markdown renderer checks
  `block.languages.includes(lang)`, where marked passes the whole info string as `lang`. A fence whose info string is
  `mermaid reader-diagram` falls through to a plain code block: the fallback is shown as readable Mermaid source, not
  as a diagram.
- **VS Code with the Markdown Mermaid extension (bierner): yes.** It matches `\bmermaid\b` inside the info string.
  VS Code's built-in notebook renderer has no Mermaid plugin in the code read; the extension's README says it was
  merged into VS Code 1.121, not verified from source.

So ADR-0047 Decision 1's hypothesis ("that those tools render the fallback's fence") holds for VS Code with the
extension and fails for JupyterLab, where the block stays readable text. The info string is fixed by the accepted
ADR, so this is recorded for the owner (docs/progress.yaml V.diagram-server `ask`), not changed here.

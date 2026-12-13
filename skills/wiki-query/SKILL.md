---
name: wiki-query
description: Answer a question from the user's 2nd Brain wiki, and file useful answers back into it. Use for any question about the user, their family, health, home, finances, interests, work, side projects, plans or past decisions, before searching anywhere else.
---

# Answer from the wiki

> **Paths.** Run commands from the wiki root: the synced `2nd_Brain` folder that holds `AGENTS.md`, `wiki/` and `raw/` (`$BRAIN_WIKI_PATH` when set). `<skills>` is the folder that holds the `wiki-*` skill folders: in Hermes it's the second-brain plugin's `skills/` folder (the parent of this skill's `skill_dir`; sibling skills load as `second-brain:wiki-…`), in Claude Code `~/.claude/skills`, in Codex `~/.agents/skills`.

The wiki already holds the synthesis, so answer from it rather than from raw files or memory.

## 1. Find the pages

Pick the first search route that works. Say which one you used if the answer seems thin.

In Hermes with the second-brain plugin, matching excerpts may already be in the message (a `<second-brain-recall>` block). They are leads, not the answer: open the pages they point to. The `wiki_search` tool runs the same keyword search on demand, a quick start before Route A or B.

### Route A: qmd (preferred when available)
[qmd](https://github.com/tobi/qmd) is a local search engine for markdown: keyword (BM25), semantic and re-ranked hybrid search, all on this machine, so nothing leaves it.

1. Check it's there: `qmd status`. If the command isn't found, go to "If qmd is missing" below.
2. First use on this machine: if `qmd collection list` has no `brain-wiki` collection, create it from the repo root, then embed:
   ```
   qmd collection add ./wiki --name brain-wiki --mask "**/*.md"   # from the wiki root
   qmd context add qmd://brain-wiki "Personal knowledge wiki: people, topics, projects, sources"
   qmd embed
   ```
   The first `qmd embed` downloads a ~300 MB model and takes about a minute for this wiki on a CPU.
3. Refresh, then run both of these fast searches:
   ```
   qmd update
   qmd search "<2-4 keywords>" -c brain-wiki --json -n 8     # keyword (BM25), instant
   qmd vsearch "<the question>" -c brain-wiki --json -n 8     # semantic, a few seconds
   ```
   `search` needs keywords, not a sentence: "steps target" works, "what's my daily steps target?" returns nothing. `vsearch` takes the question as asked and finds pages that share no words with it ("what am I supposed to eat" → fitness).
4. Only if those are thin or point in different directions, run the best-quality search:
   ```
   qmd query "<the question>" -c brain-wiki --json -n 8      # hybrid + re-ranking
   ```
   Its first run downloads ~1.7 GB of models. On a machine without GPU acceleration it can take over a minute per question; on Apple Silicon it's usually much faster.
5. If your harness has qmd's MCP server connected, its `query` and `get` tools do the same thing.
6. Open the top results in full. **A high score is not an answer**: re-ranking can score a page highly for a question it doesn't answer (in testing, "what is my blood type?" scored a GP page 0.75). If none of the pages you read contains the answer, the wiki doesn't know.

Only `wiki/` is indexed, not `raw/`. That keeps answers grounded in the compiled pages and keeps raw personal exports out of the search index.

### If qmd is missing
- Look for a `setup | qmd` entry in `wiki/log.md`. If the user already declined, or it couldn't be installed on this machine, go straight to Route B and don't ask again.
- Otherwise, offer once: "qmd would make wiki search faster and smarter. Install it? (`npm install -g @tobilu/qmd`, needs Node 22+; on macOS also `brew install sqlite`; local models are about 300 MB for semantic search and 2 GB with re-ranking.)"
  - Yes → install. If the global install fails on permissions, install to a user folder instead (`NPM_CONFIG_PREFIX=~/.npm-global npm install -g @tobilu/qmd`, then use `~/.npm-global/bin/qmd`), or run it through `npx @tobilu/qmd`. Never use `sudo` without asking. Then set up as in Route A step 2 and log `## [YYYY-MM-DD] setup | qmd installed (<machine or harness>)`.
  - No, or the install fails, or you can't run commands → log `## [YYYY-MM-DD] setup | qmd declined (<machine or harness>)` or `… qmd unavailable (<reason>)`, then use Route B.
- In an unattended run, never install anything: use Route B.

### Route B: index + text search (fallback)
Do both steps: the index alone misses details its one-line summaries don't mention (in testing, a question about a family member's appointment matched nothing in `index.md`; text search found 4 pages).
- Read `wiki/index.md` and pick the relevant pages from their one-line summaries.
- If you can run commands, search the text: `grep -rilE "<term1>|<term2>" wiki/` (or `rg -il`). First turn the question into the words the wiki would use: "what should I eat?" → `calories|kcal|protein|macros`; "when's the dentist?" → `dentist|check-up`. A word from the question alone ("eat") can find nothing.
- Read the pages you picked. Follow their links and `## Linked from` sections to related pages.

### Either route
- Read `wiki/open-questions.md` if the topic might be disputed.
- Go to `raw/` only to check a specific cited fact, or when the wiki has a gap. If you use raw, say so.

## 2. Answer
- Short and direct, in the user's preferred style (the how-to-help page `AGENTS.md` names, if any).
- Cite the wiki pages you used as links.
- If pages disagree, or the answer rests on something marked "not confirmed", say so plainly.
- If the wiki doesn't know, say that; don't fill the gap from general knowledge without labelling it.

## 3. File it back (only if reusable)
If the answer is worth keeping (a comparison, plan, analysis, timeline), offer to save it. On yes:
- Write it as a new page (usually `wiki/topics/` or `wiki/projects/`), citing the pages it drew from. A plan, spec, PRD or task list for a project is a project document instead: put it in `wiki/projects/<project>/` with `type: doc` (see "Project documents" in `AGENTS.md`).
- Add it to `wiki/index.md`, link it from the pages it relates to.
- Append `## [YYYY-MM-DD] query | <title>` to `wiki/log.md`.

A one-off lookup ("when is the dentist?") is not filed.

## 4. Notice gaps
If the question exposed a gap or a stale fact, add it to `wiki/open-questions.md`.

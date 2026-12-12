---
name: wiki-ingest
description: Add a new source from raw/ into the user's 2nd Brain wiki. Use when the user drops a file into raw/, says "ingest" with a file name, or hands over an export (agent memory, chat export, notes, document) to be filed into the wiki.
---

# Ingest a source

> **Paths.** Run commands from the wiki root: the synced `2nd_Brain` folder that holds `AGENTS.md`, `wiki/` and `raw/` (`$BRAIN_WIKI_PATH` when set). `<skills>` is the folder that holds the `wiki-*` skill folders: in Hermes it's the second-brain plugin's `skills/` folder (the parent of this skill's `skill_dir`; sibling skills load as `second-brain:wiki-…`), in Claude Code `~/.claude/skills`, in Codex `~/.agents/skills`.

A source is compiled into the wiki once, so later questions don't re-read raw files. One source often touches 10–15 pages. Rules for page format, citations and links are in `AGENTS.md`; this file is only the workflow.

## 0. What to ingest
If the user names a file, ingest that. Otherwise get the queue of raw files no page cites yet: `python3 "<skills>/wiki-lint/scripts/lint.py" --pending` (this includes new notes in `raw/inbox/`). In a background run, follow the unattended rules in the `wiki-jobs` skill.

## 1. Land it in raw/
- If the file isn't in `raw/` yet, save it there: `raw/<source-name>-<YYYY-MM-DD>/` for a set of files, `raw/<name>.<ext>` for one.
- **Before anything else, scan it for secrets** (tokens, passwords, API keys, signed links). If you find one, redact it in the copy (`[REDACTED-TOKEN]`), say so in its source page, and tell the user which secret to rotate.
- After this step, never edit the raw file again.
- Inbox notes (`raw/inbox/…`) are already in place. Cite each one by its own path: a note only leaves the queue once a page cites it. Notes saved by agents (the `wiki-capture` skill or the `wiki_capture` tool) have `type: inbox-note` frontmatter naming the agent; treat them like the user's own notes, but a claim the note marks "not confirmed" stays that way.

## 2. Read and discuss
- Read the source in full. For a large file, read it in parts; don't skim.
- Tell the user 3–5 key takeaways in a few lines. If it's unclear what matters, ask one short question about what to emphasise. In an unattended run, skip the question and note your choice in the log.

## 3. Write the source page
**Inbox notes skip this step**: a short note from `raw/inbox/` doesn't get its own page. Cite it directly on the pages it updates, and list it in the log entry.

`wiki/sources/<source-name>.md` with `type: source`: what it is, its date, what it contains (a small table for multi-file sources), how faithful it is (verbatim, redacted, digest), what's missing, and a "Pages it feeds" list linking every page you touch.

## 4. Update the wiki
- Read `wiki/index.md`, then every page the source affects: people, topics, projects, `overview.md`.
- Add facts with citations. Update the `updated:` date and `sources:` list in each page's header.
- New person, project or topic with enough substance → new page from the format in `AGENTS.md`.
- Newer information replaces older: move the old claim under `## Superseded`.

## 5. Flag what doesn't fit
Contradictions you can't settle, stale claims, loose ends and gaps go to `wiki/open-questions.md`, each linking the pages involved.

## 6. Record it
- `wiki/index.md`: one line for each new page.
- `wiki/log.md`: append `## [YYYY-MM-DD] ingest | <source name>` with source path, pages created, pages updated, and items flagged.

## 7. Finish with lint
Run the `wiki-lint` skill (it also refreshes the qmd index if qmd is installed). Tell the user in a few lines what changed and what needs their decision.

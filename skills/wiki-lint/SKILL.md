---
name: wiki-lint
description: Health-check the user's 2nd Brain wiki - broken links, missing citations, pages missing from the index, stale open items, leaked secrets, contradictions - and fix what's safe. Use when the user says "lint" or "health check", at the end of every ingest, and on a schedule set up in the agent harness.
---

# Lint the wiki

> **Paths.** Run commands from the wiki root: the synced `2nd_Brain` folder that holds `AGENTS.md`, `wiki/` and `raw/` (`$BRAIN_WIKI_PATH` when set). `<skills>` is the folder that holds the `wiki-*` skill folders: in Hermes it's the second-brain plugin's `skills/` folder (the parent of this skill's `skill_dir`; sibling skills load as `second-brain:wiki-…`), in Claude Code `~/.claude/skills`, in Codex `~/.agents/skills`.

Two passes: a script for what can be checked mechanically, then your judgement for what can't. Works the same in chat and in an unattended scheduled run; the differences are marked.

## 1. Mechanical pass
If you can run commands, from the repo root:

```
python3 "<skills>/wiki-lint/scripts/lint.py" --fix --by "<agent name> (<harness>, <chat|scheduled>)"
```

`--fix` turns `(src: raw/…)` citations into clickable links and refreshes each page's generated `## Linked from` section. It never touches `raw/`. Every run appends one row to `wiki/lint-log.md` (when, by whom, mode, counts), so there's always a record even when nothing changes.

Then act on its report:

- **ERROR broken link / citation not found / citation link broken**: fix the path, or remove the claim if its source is gone.
- **ERROR not listed in wiki/index.md**: add a one-line entry.
- **ERROR doc pages belong in … / doc kind / doc project / doc status / no summary page**: a project document (`type: doc`) is misfiled or its header is wrong. Move it into `wiki/projects/<project>/`, fix `kind`, `project` or `status` (allowed values are in the message), or create the project's summary page. See "Project documents" in `AGENTS.md`.
- **ERROR possible secret**: in `wiki/`, remove it. In `raw/`, tell the user (raw is immutable; they decide whether to replace the file with a redacted copy) and which secret to rotate.
- **WARN no citation**: add the source, or mark the line "not confirmed".
- **WARN not ingested yet**: a raw file no page cites. Run `wiki-ingest` on it (or leave it for the next `ingest-pending` job).
- **WARN open item with past date**: the event has passed. Mark it done, move it to `## Timeline`, or ask the user what happened.

Re-run until there are no errors. Each re-run adds its own row to the lint log; that's expected.

If qmd is installed (`qmd status` works), refresh its index after fixes: `qmd update && qmd embed`.

If you can't run commands, do the same checks by reading the pages: every relative link and cited `raw/` path exists, every page is in `wiki/index.md`, every fact line has a citation, no open event is past its date. Then append a row to `wiki/lint-log.md` by hand, mode `manual`.

## 2. Judgement pass
Read `wiki/open-questions.md`, `wiki/overview.md` and the pages updated since the last lint (compare `wiki/log.md` with the last rows of `wiki/lint-log.md`). Look for:
- Contradictions between pages, or a newer source that supersedes an older claim.
- People, projects or topics mentioned on several pages without their own page.
- `overview.md` "Now" section out of date.
- Open questions that a page now answers: resolve them.

Fix what's clearly safe. Put the rest in `wiki/open-questions.md`. Don't change facts on a guess.

**Unattended run:** no questions, no installs, no new pages. Fix only mechanical errors and obvious housekeeping (index entries, links, past events moved to Timeline). Everything that needs judgement goes to `wiki/open-questions.md`.

## 3. Record it
- `wiki/lint-log.md` already has the script's row.
- Only if this pass changed page content: append to `wiki/log.md` `## [YYYY-MM-DD] lint` with what changed and what was added to open questions.
- In chat, tell the user the 2–3 things that need their decision. In an unattended run, leave them in `wiki/open-questions.md`.

## Scheduling
Scheduled lint runs go through the `wiki-jobs` skill (job `lint`), which adds the lock and the unattended rules. Setup per client is in `SETUP.md`.

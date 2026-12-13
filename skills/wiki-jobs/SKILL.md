---
name: wiki-jobs
description: Run a scheduled background job on the user's 2nd Brain wiki - ingest whatever is waiting in raw/, or lint the wiki - safely and unattended. Use when a scheduler (Claude scheduled task, Codex scheduled task, Hermes cron, or similar) starts a run with "run the wiki-jobs skill, job" plus the job name.
---

# Background wiki jobs

> **Paths.** Run commands from the wiki root: the synced `2nd_Brain` folder that holds `AGENTS.md`, `wiki/` and `raw/` (`$BRAIN_WIKI_PATH` when set). `<skills>` is the folder that holds the `wiki-*` skill folders: in Hermes it's the second-brain plugin's `skills/` folder (the parent of this skill's `skill_dir`; sibling skills load as `second-brain:wiki-…`), in Claude Code `~/.claude/skills`, in Codex `~/.agents/skills`.

The repo defines the jobs; each client's scheduler only decides when they run. Paste the prompt below into the scheduler of **one** client: the one named in the latest `setup | scheduler` entry in `wiki/log.md`. Two schedulers would fight over the same pages; the lock stops them overlapping, but not duplicate work.

## Jobs

| Job | Cadence | What it does |
|---|---|---|
| `ingest-pending` | When `raw/` changes, and hourly while files wait | Ingests every raw/ file no wiki page cites yet (new exports, notes dropped in `raw/inbox/`). Schedulers that can watch use `scripts/watch.py` (below); others run it hourly |
| `lint` | Hourly | Runs the wiki-lint skill |

Scheduler prompt (same for every client, change only the job name):

> In the 2nd_Brain folder, read AGENTS.md, then run the wiki-jobs skill, job `ingest-pending`. You are unattended: don't ask questions. Name yourself as "<client> on <machine>".

Both jobs run often, so add to the prompt: *"Your final reply is a notification to the user: list only what needs their manual action. If nothing does, or the run was skipped because the wiki was busy, reply with exactly [SILENT]."*

**Where the reply goes.** Findings that need the user's manual action go to the client's inbox *and* to every messaging channel the user has set up (for example WhatsApp and Telegram), so they see them without opening the wiki. Everything else stays in `wiki/log.md` and `wiki/lint-log.md`. Set this in the scheduler's delivery settings (Hermes: `references/hermes.md` in the `second-brain-admin` skill). Clients that can only deliver to one place use their inbox or notifications.

**Watching `raw/`.** If the scheduler can run a cheap script each tick and start the agent only when its output changes (Hermes cron monitor mode), schedule `ingest-pending` every 5 minutes with this as the monitor, run from the wiki root:
```
python3 "<skills>/wiki-jobs/scripts/watch.py" --state <file outside the wiki folder>
```
It prints the queue plus the current hour while files wait, and repeats its last output when the queue is empty or the wiki is busy. So the agent runs within minutes of a new raw/ file, retries hourly while files still wait, and never runs for an empty queue. Without monitor support, schedule `ingest-pending` hourly (`0 * * * *`); an empty run stops after the queue check, but still costs an agent session.

## Steps for every job

Run from the repo root. `<me>` is the name from the prompt, e.g. `Claude Desktop on MacBook Air`.

1. **Take the lock.**
   ```
   python3 "<skills>/wiki-jobs/scripts/lock.py" acquire --by "<me>" --job <job>
   ```
   Exit code 3 means another run holds it (another job, agent or machine): stop now and report "skipped: wiki busy". Don't touch any file.
2. **Run the job** (below).
3. **Release the lock**, even if the job failed:
   ```
   python3 "<skills>/wiki-jobs/scripts/lock.py" release --by "<me>" --job <job>
   ```
4. **Report** only what needs the user's manual action, one short bullet each, linking the `wiki/open-questions.md` item: new items under `## Needs you (from background runs)`, raw files held back for secrets, auto-created pages to review, lint errors you couldn't fix. Don't list routine changes; `wiki/log.md` has them. If nothing needs the user, the whole reply is the scheduler's silent token (`[SILENT]` in Hermes), or a one-line "nothing needs you" where the client has none.

If you can't run commands at all, you can't run background jobs safely: stop and say so.

## Job: ingest-pending
1. Get the queue:
   ```
   python3 "<skills>/wiki-lint/scripts/lint.py" --pending
   ```
   Empty → release the lock and stop. Nothing is logged for an empty run.
2. For each file, oldest first, follow the `wiki-ingest` skill with the unattended rules below. Stop after 10 files or about 30 minutes; the rest waits for the next run.
3. Finish with the `lint` job steps (the lock is already yours).

## Job: lint
Follow the `wiki-lint` skill as an unattended run, with `--by "<me>"`.

## Unattended rules
These override the interactive parts of the other skills.
- **No questions, no installs, no network calls** beyond what the job needs. Write anything that needs the user to `wiki/open-questions.md` under a heading `## Needs you (from background runs)`.
- **Secrets:** if a raw file holds a secret, don't ingest that file and don't copy the secret anywhere. Add an open question naming the file and the kind of secret, unless one already names that file (it stays in the queue until the user replaces it). Leave the file as it is.
- **New pages:** allowed, but put `review: auto-created <YYYY-MM-DD>` in their frontmatter and list them in the open question for that run.
- **Contradictions:** never pick a side on a guess. Record both under `## Superseded` or in open questions.
- **Facts about the user's health, money or family:** add them only with a citation and exactly as the source says. Don't infer.
- **Log every run that changed something** in `wiki/log.md` with `(unattended, <me>)` in the heading. The lint script logs itself in `wiki/lint-log.md`.

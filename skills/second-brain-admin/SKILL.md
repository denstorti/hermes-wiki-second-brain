---
name: second-brain-admin
description: Maintain the user's 2nd Brain itself - change its rules (AGENTS.md, SETUP.md), its folder structure and page conventions, the skills and scripts in the second-brain repo and its GitHub releases (semver bumps), background-job scheduling, and how each AI client is set up. Use when the user asks to change how the wiki works rather than what it says, asks to cut a release, or says second-brain-admin. Not for ingesting, answering or linting content.
---

# Administer the 2nd Brain

> **Paths.** `<wiki>` is the synced `2nd_Brain` folder that holds `AGENTS.md`, `SETUP.md`, `wiki/` and `raw/` (`$BRAIN_WIKI_PATH` when set; quote it, the iCloud path has spaces). `<repo>` is a clone of the repo `denstorti/hermes-wiki-second-brain` (usually `~/Developer/hermes-wiki-second-brain`). `<skills>` is `<repo>/skills`.

The wiki has two halves. Change them together:
- **Content and rules** in `<wiki>`: `AGENTS.md` (the rules), `SETUP.md` (machines, clients, scheduling), `wiki/` (pages), `raw/` (sources, immutable).
- **Behaviour** in `<repo>`: the skills and their scripts (`wiki-lint/scripts/lint.py`, `wiki-jobs/scripts/lock.py`), the Hermes plugin (`__init__.py`, `wiki.py`, `plugin.yaml`), the Claude plugin (`.claude-plugin/`, `hooks/`, `scripts/claude_hook.py`), and the OpenClaw plugin (`openclaw.plugin.json`, `package.json`, `openclaw/index.js`, `scripts/brain_cli.py`).

Content work goes through the other skills: `wiki-ingest`, `wiki-query`, `wiki-lint`, `wiki-jobs`, `wiki-capture`. This skill changes the system they run on.

## Always
1. **Read the specs first.** Read `AGENTS.md`, `SETUP.md` and every skill the change touches. They change often, so don't work from memory.
2. **Get the user's OK before changing rules.** `AGENTS.md`, `SETUP.md` and the repo skills change only after they agree. Propose the change in a few lines (what, why, which files) and wait. Small fixes they asked for by name count as agreed.
3. **Mirror every change.** One rule usually lives in several places (see the table below). Update all of them, and list the files they didn't name so they can veto them.
4. **Grep for the old wording** across the wiki folder's `AGENTS.md` and `SETUP.md`, plus `<repo>/skills`, `<repo>/README.md`, `<repo>/*.py` and `<repo>/.claude-plugin`. No stale copies.
5. **Log the change** in `<wiki>/wiki/log.md`. Rule, structure or skill changes get `## [YYYY-MM-DD] schema | <title>`. Machine, client or scheduler changes get `## [YYYY-MM-DD] setup | <title>`. Add bullets naming the files changed. Append only, keep the blank line before the heading, and never rewrite old entries.
6. **Lint at the end.** From `<wiki>`, run `python3 "<skills>/wiki-lint/scripts/lint.py" --no-log` (or `--fix --by "<me> (admin)"` after a structure change). It must show 0 errors.
7. **Never** edit, rename, move or delete anything in `raw/`. Never put a secret in `<wiki>` or the repo, and never commit wiki content to the repo.

## Where each rule lives

| Change | Update |
|---|---|
| A content rule (citations, dates, page format, contradictions) | `AGENTS.md`; the skills that apply it (`wiki-ingest`, `wiki-query`, `wiki-lint`); `lint.py` if it's checked mechanically |
| `wiki/` layout: a folder or special page added, renamed or removed | `AGENTS.md` (Layers, wiki/ layout, `type:` list); `wiki/index.md` groups; skills that name the folder (`grep -rn "topics/" <skills>`); `lint.py` (`NO_BACKLINKS`, paths); `wiki.py` (`_SKIP_PAGES`, `_NO_RECALL`); `tests/` |
| `raw/` layout (a new subfolder, a changed inbox) | `AGENTS.md` Layers; `wiki-ingest`, `wiki-capture`; `wiki.py` `capture()` and `__init__.py` status; `lint.py` pending logic (`raw/inbox` is special-cased); `SETUP.md` §6 |
| A job or its cadence | `wiki-jobs` job table and prompt; `SETUP.md` §5; the `wiki-jobs` row of the `AGENTS.md` skills table; the scheduler itself |
| A skill added, renamed or removed | `skills/<name>/SKILL.md`; the `AGENTS.md` skills table; the `SETUP.md` §4 skill list; `README.md` Skills row; the `__init__.py` docstring; the `.claude-plugin/plugin.json` and `openclaw.plugin.json` descriptions |
| Where the wiki folder is found | `wiki.py` `CANDIDATES`; `plugin.yaml` `wiki_path` text; `SETUP.md` §1 and §4 |
| Client install or plugin behaviour | `SETUP.md` §4; `README.md`; `references/clients.md` |

## Changing the folder structure
1. Propose the new layout. Show a before and after tree, the pages that move, and the files from the table above.
2. Run the mechanical baseline first: `lint.py --no-log` must show 0 errors before you start, so new errors come from your change.
3. Do the moves inside `wiki/` only. `<wiki>` isn't a git repo, so use plain `mv` and update every relative link that points at a moved page (`grep -rln "old-folder/page" wiki/`), plus links *inside* moved pages that now sit at a different depth. Keep file names lowercase-kebab-case.
4. Update `wiki/index.md` (entries and group headings) and any `type:` frontmatter whose meaning changed.
5. Make the repo-side changes (scripts, `wiki.py`, skills, tests). Run the repo checks (next section).
6. Run `lint.py --fix --by "<me> (admin)"` from `<wiki>`. That refreshes backlinks and clickable citations. Fix every broken link it reports, then run it again with `--no-log` until it shows 0 errors.
7. Bring the rules in line with the new layout (the Layers and layout sections of `AGENTS.md`), log `schema | …`, and tell the user what moved.

`raw/` can only grow: a new subfolder for new files is fine, but existing files stay where they are. If the user wants raw files reorganised, they do it themselves, and you then fix the citations.

## Changing the repo (skills, scripts, plugins)
Edit only in `<repo>`. Never edit an installed copy (`~/.hermes/plugins/second-brain`, `~/.hermes/profiles/*/plugins/second-brain`, the Claude plugin cache): the next update overwrites it.

```sh
cd <repo> && git pull
# edit …
python3 -m pytest tests -q
hermes plugins validate .            # if Hermes is installed
claude plugin validate .             # if Claude Code is installed
```

- Skill descriptions: at most 1,024 characters, no XML-like tags such as `<file>` (Claude rejects them; a test checks this). Start each one with what it does and add a "Use when …" clause.
- The plugins register every `skills/*/SKILL.md` on their own. Link-based installs loop over `skills/*` (`SETUP.md` §4), so a new skill reaches them after a pull. Re-run the loop to add its link.
- The Hermes install scanner blocks skill text that looks like a persistence attack: a wiki-folder path written with a slash in front of the rules file (read as a shell redirect), an imperative verb directly aimed at the rules file, or piped shell examples. Describe the change instead ("bring the rules in `AGENTS.md` in line"). `hermes plugins validate .` runs the same scan.
- Don't edit `version` by hand in feature commits. The release script sets it in `plugin.yaml`, `.claude-plugin/plugin.json`, `openclaw.plugin.json` and `package.json` together (next section).
- Commit with a message that says what changed and why, then `git push`. The repo is public: never commit wiki content, names, paths or examples taken from the wiki, personal data, or secrets. Use made-up examples (`Alex Example`).

Then cut a release (next section) and roll it out to every client in use (see `references/clients.md`):
- Hermes, per agent: `hermes plugins update second-brain`, plus `hermes -p <agent> plugins update second-brain` for each named agent. New sessions pick up the change.
- Claude Code: `/plugin update`. Claude Desktop or the ChatGPT workspace: re-upload `second-brain-claude.zip` from the GitHub release (or build it with `./scripts/build-claude-zip.sh`). Uploads are copies, so they go stale.
- Codex and linked installs: `git -C <repo> pull`. OpenClaw (linked): `git -C <repo> pull`, then `openclaw gateway restart`.

## Releasing
Every change that reaches users ends in a GitHub release, so each client can tell what it runs. `scripts/release.py` (in this skill's folder) does the mechanics; you pick the level and write the notes.

1. `python3 "<skills>/second-brain-admin/scripts/release.py" plan` from `<repo>`: last tag, commits since, and the version each level gives.
2. Pick the level from the **biggest** change since the last tag:
   - **major**: breaks an existing install or wiki. A skill, tool, script flag or plugin setting removed or renamed; a wiki layout or rule change that needs pages migrated; a higher minimum Python. Ask the user before a major release.
   - **minor**: something new or behaving differently but compatible. A new skill, tool, script, hook, job or setting; a changed job cadence; a new lint check.
   - **patch**: fixes, wording, docs and tests only.
   - **current**: the manifests already carry an unreleased version newer than the last tag (older commits bumped by hand). Release that as is.
3. Write the notes to a file in the scratch folder, in the style of the earlier releases (`gh release view <tag>`, if any): one-line summary, then `### New`, `### Changed`, `### Fixed` (only the ones that apply), each bullet saying what changed for the user and why, then `### Install` with the update commands from `references/clients.md`. No wiki content or personal data: the notes go to GitHub. The script appends the compare link.
4. Dry run, then publish, with a Python that has pytest:
   ```
   python3 "<skills>/second-brain-admin/scripts/release.py" publish <level> --title "<few words>" --notes-file <file> --dry-run
   python3 "<skills>/second-brain-admin/scripts/release.py" publish <level> --title "<few words>" --notes-file <file>
   ```
   It refuses unless you're on `main`, clean, in sync with `origin`, with matching manifest versions, passing tests and validators. Then it bumps all the manifests, commits `Release X.Y.Z: <title>`, tags `X.Y.Z` (no `v`, like the earlier tags), pushes, builds the Claude ZIP and creates the release with the ZIP attached.
5. Check it: `gh release view X.Y.Z` shows the ZIP; `git -C <repo> log -1` is the release commit. Then roll out (above).

If a publish fails after the tag is pushed, don't delete or move the tag: fix the cause and finish by hand (`gh release create X.Y.Z dist/second-brain-claude.zip --title … --notes-file …`), or release a patch on top.

## Scheduling background jobs
The `wiki-jobs` skill defines the jobs. A scheduler only decides when they run, and only **one** client on one machine schedules them.
1. `grep -n "setup | scheduler" <wiki>/wiki/log.md`: the latest entry names the current owner. If you're moving scheduling to another client, ask the user first, then pause the old jobs before creating new ones.
2. Preflight from `<wiki>`: `python3 --version` (3.9 or later), `lint.py --no-log`, `lint.py --pending`. Get the machine name (`scutil --get ComputerName` on macOS).
3. Create each job with the exact scheduler prompt from `wiki-jobs`, naming the client and machine. Set the working folder to `<wiki>` and the timezone to Australia/Sydney. Run `ingest-pending` every 5 minutes with the `watch.py` monitor where the scheduler supports it (else hourly at `0 * * * *`), and `lint` at `30 * * * *`, so the runs rarely fight over the lock.
4. Log `## [date] setup | scheduler: <client> on <machine>` with the cadence and job IDs. Log again whenever the cadence or owner changes.
5. Frequent jobs cost a full LLM session per run. Tell the user, and set them to report only when something needs the user.

Client specifics (Hermes cron and config, verifying a run): `references/hermes.md`, and `SETUP.md` §5 for Claude and Codex.

**Verifying a run.** A scheduler's "ok" proves nothing. Check that `wiki/lint-log.md` has a new row signed with the job's name and that `.agents/run.lock` is gone. `wiki/log.md` gets an entry only when the run changed content.

## Reply to the user
Keep it short:
- What changed, and why.
- Every file touched, with the ones they didn't name flagged.
- What you verified, from real output: tests, validate, lint counts, job IDs and next run, the release URL.
- What they have to do themselves: re-upload a ZIP, update another machine, approve a pending question.

# second-brain

A personal 2nd Brain (an [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)) as long-term memory for every agent.

This repo holds the **behaviour**: the wiki skills, their scripts, and a Hermes plugin. The **content** (`AGENTS.md`, `wiki/`, `raw/`) is not here. It lives in a synced folder (iCloud, or Google Drive for desktop in Mirror mode) on each machine. Never commit wiki content to this repo.

## Architecture

```mermaid
flowchart LR
    subgraph Messaging["Messaging apps"]
        CHATAPPS["Telegram, WhatsApp, …"]
    end

    subgraph Machine["Each machine (all local)"]
        subgraph Hermes["Hermes Agent"]
            GATEWAY["Gateway<br/>(launchd service)"]
            DEFAULT["default agent<br/>chats"]
            subgraph Routines["wiki agent cron routines"]
                INGEST["ingest-pending<br/>every 5 min, watch.py monitor:<br/>runs on a new raw/ file,<br/>hourly while files wait"]
                LINT["lint<br/>hourly at :30"]
            end
            LLMWIKI["wiki agent (own profile)<br/>background wiki work"]
        end

        CLAUDE["Claude Code / Desktop<br/>plugin: skills + hooks"]
        CODEX["Codex / ChatGPT desktop<br/>linked skills, no hooks"]

        subgraph Plugin["second-brain plugin (this repo)"]
            RECALL["Auto-recall hooks<br/>BM25 search of wiki/"]
            TOOLS["Tools<br/>wiki_search · wiki_capture"]
            SKILLS[["Skills<br/>wiki-query · wiki-capture<br/>wiki-ingest · wiki-lint<br/>wiki-jobs · second-brain-admin"]]
            SCRIPTS["Scripts<br/>lint.py · lock.py · watch.py"]
        end

        FOLDER[("2nd_Brain folder<br/>AGENTS.md · SETUP.md<br/>wiki/ · raw/ · raw/inbox/")]
    end

    subgraph Cloud["Cloud sync"]
        ICLOUD[("iCloud Drive")]
        GDRIVE[("Google Drive<br/>(Mirror files)")]
    end

    CHATAPPS <-->|gateway platforms| GATEWAY
    GATEWAY --> DEFAULT
    GATEWAY -->|runs cron| Routines
    Routines --> LLMWIKI

    DEFAULT --> Plugin
    LLMWIKI --> Plugin
    CLAUDE --> Plugin
    CODEX --> SKILLS

    RECALL -->|read| FOLDER
    TOOLS -->|"read wiki/, capture to raw/inbox/"| FOLDER
    SKILLS -->|"query, ingest, lint wiki/"| FOLDER
    SCRIPTS -->|"queue, lock, checks"| FOLDER

    FOLDER <-->|sync| ICLOUD
    FOLDER <-->|sync| GDRIVE
```

The content only ever lives in the synced folder. Clients read it from local disk through the plugin; nothing in this repo talks to iCloud or Drive. Chats capture notes into `raw/inbox/`; a dedicated wiki agent (a separate Hermes profile) runs the routines that ingest them into `wiki/` and lint it. Chats from messaging apps reach the default agent through the Hermes gateway.

## What it does in Hermes

| Piece | What |
|---|---|
| Auto-recall (`pre_llm_call` hook) | On the first message of a session, one line reminding the agent to check and save to the wiki. Before each turn, a local keyword (BM25) search of `wiki/` sections. When the message is really about something in the wiki, up to 3 excerpts (≈2,400 chars) are added to that turn in a `<second-brain-recall>` block. Unrelated messages get nothing. Each excerpt is added once per session. Skipped in cron runs. |
| `wiki_search` tool | The same search, on demand. |
| `wiki_capture` tool | Saves a note to `raw/inbox/YYYY-MM-DD-HHMM-<words>.md` when the user says "remember…" or a conversation settles something durable. Never edits `wiki/`; the scheduled `ingest-pending` job files the note. Secrets are redacted. |
| Skills | `second-brain:wiki-query`, `wiki-ingest`, `wiki-lint`, `wiki-jobs`, `wiki-capture`, and `second-brain-admin` for maintaining the 2nd Brain itself (rules, folder structure, skills, scheduling, client setup, releases). |

Everything runs locally; the only thing that leaves the machine is the excerpt text sent to the model with the turn.

## Install (each machine, each Hermes agent/profile)

```sh
hermes plugins install denstorti/hermes-wiki-second-brain --enable          # default agent
hermes -p <agent> plugins install denstorti/hermes-wiki-second-brain --enable   # a named agent
```

The wiki folder is found automatically at the usual iCloud / Google Drive paths (see `CANDIDATES` in `wiki.py`). Elsewhere, set it:

```sh
hermes plugins config second-brain        # wiki_path, recall on/off, limits
```

`$BRAIN_WIKI_PATH` also works, but only in the process that runs the agent. Chats usually run in the gateway, which doesn't see a variable exported in your shell, so use the setting.

New sessions pick the plugin up. Update with `hermes plugins update second-brain`.

## Claude (Code and Desktop)

The repo is also a Claude plugin (`.claude-plugin/plugin.json`): the same skills, plus hooks that do the same auto-recall (`SessionStart` reminder, `UserPromptSubmit` excerpts) via `scripts/claude_hook.py`. The hooks print nothing when the wiki folder isn't on the machine.

```sh
# Claude Code: the repo is its own marketplace
/plugin install second-brain --marketplace denstorti/hermes-wiki-second-brain
# Claude Desktop: build the ZIP and upload it in Customize → Plugins → Upload
./scripts/build-claude-zip.sh          # → dist/second-brain-claude.zip
```

Don't upload GitHub's "Download ZIP": it nests everything in a `second-brain-main/` folder, and Claude Desktop needs `.claude-plugin/plugin.json` at the top. Skill descriptions must not contain anything that looks like an XML tag (`<file>`); Claude rejects them.

## Codex / ChatGPT desktop

The skills are plain [Agent Skills](https://agentskills.io) folders. Clone this repo and link them:

```sh
git clone git@github.com:denstorti/hermes-wiki-second-brain.git ~/Developer/hermes-wiki-second-brain
mkdir -p ~/.agents/skills && for s in ~/Developer/hermes-wiki-second-brain/skills/*; do ln -sfn "$s" ~/.agents/skills/; done
```

No auto-recall there: tell it in its global instructions (`~/.codex/AGENTS.md`) to use `wiki-query` for personal questions and `wiki-capture` for things worth remembering.

Scripts (`lint.py`, `lock.py`) find the wiki from the current folder or `$BRAIN_WIKI_PATH`, so run them from the wiki root:

```sh
cd "<wiki root>" && python3 ~/Developer/hermes-wiki-second-brain/skills/wiki-lint/scripts/lint.py --no-log
```

## Develop

```sh
python3 -m pytest tests -q          # standard library + pytest
hermes plugins doctor . && hermes plugins validate .
claude plugin validate .
hermes second-brain recall "when is the car service?"   # what auto-recall would add
```

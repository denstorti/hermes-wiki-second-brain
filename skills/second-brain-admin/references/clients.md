# Where each AI client gets the wiki skills

The skills live in the repo `denstorti/hermes-wiki-second-brain` (`skills/`). The wiki folder holds content only. Prefer the plugin or links to a clone, so a repo change reaches every client after an update. Use copies only where the client can't read the disk. `SETUP.md` §4 is the user-facing version of this table; keep the two consistent.

| Client | Install | Update after a repo change | Check | Auto-recall |
|---|---|---|---|---|
| Hermes | `hermes [-p <agent>] plugins install denstorti/hermes-wiki-second-brain --enable`, per agent per machine | `hermes [-p <agent>] plugins update second-brain` | `hermes [-p <agent>] second-brain status`; `plugins list` | Yes (`pre_llm_call` hook), plus `wiki_search` / `wiki_capture` tools |
| OpenClaw | `openclaw plugins install --link <repo> --accept-capabilities`, then `openclaw config set plugins.entries.second-brain.config.wikiPath "<wiki>"` and `openclaw gateway restart` | `git -C <repo> pull`, then `openclaw gateway restart` | `openclaw plugins inspect second-brain --runtime` (tools, hook, no diagnostics) | Yes (`before_prompt_build` hook), plus `wiki_search` / `wiki_capture` tools |
| Claude Code | `/plugin install second-brain --marketplace denstorti/hermes-wiki-second-brain` | `/plugin update` | `/second-brain:wiki-query` in a session | Yes (`SessionStart` / `UserPromptSubmit` hooks) |
| Claude Desktop / Cowork | `./scripts/build-claude-zip.sh`, then Customize → Plugins → Upload `dist/second-brain-claude.zip`. Needs Settings → Capabilities → Code execution | Rebuild and re-upload (uploads are copies) | Plugin listed and on | Yes, via the same hooks |
| ChatGPT desktop / Codex | Upload the same ZIP to the workspace, or link skills from a clone: `for s in <repo>/skills/*; do ln -sfn "$s" ~/.agents/skills/; done` | Re-upload, or `git -C <repo> pull` | Skills sidebar, or `/skills` in the CLI | No: hooks are dropped. Put the wiki-query / wiki-capture instruction in `~/.codex/AGENTS.md` |

Pitfalls:
- Hermes: the skills come from the plugin. Keep `skills.external_dirs` free of the repo, or every skill loads twice. Don't keep a local copy of a repo skill in `~/.hermes/skills` or `~/.hermes/profiles/<agent>/skills` either.
- OpenClaw: the plugin loads the skills itself. Don't also link them into a workspace `skills/` folder (each would load twice), and don't give the OpenClaw plugin the wiki jobs: those stay with the scheduler (Hermes).
- Link each skill folder, not the parent `skills/` folder: the scanners don't recurse.
- `~/.claude/skills/synced/` is reserved for skills synced from claude.ai. Never write there.
- `~/.agents/skills` may hold the user's other (e.g. work) skills. Add second-brain skill links there only when they ask.
- Plain ChatGPT chats run in the cloud and can't reach the folder. Only Codex tasks (the local agent) can.
- GitHub's "Download ZIP" nests everything one folder down. Claude needs `.claude-plugin/plugin.json` at the top, so always use `build-claude-zip.sh`.
- The scripts find the wiki from the current folder or `$BRAIN_WIKI_PATH`, so run them from the wiki folder.

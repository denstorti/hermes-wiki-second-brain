# Hermes specifics

## Cron jobs for the wiki
- List first, so you don't create duplicates: `hermes cron list` (or the `cronjob` tool's `list`).
- Create each job with the `wiki-jobs` scheduler prompt, the absolute wiki path, and the name "Hermes on <machine>". Set `workdir` to the wiki folder, `timezone: Australia/Sydney`, `catch_up: true`, and cron syntax.
- Change a cadence by updating the existing job (schedule and name), not by creating a new one. Then update the docs listed in the skill's table and log `setup | scheduler: …`.
- `ingest-pending` runs in monitor mode: schedule `*/5 * * * *` and `--monitor-script` pointing at a wrapper in the profile's `scripts/` folder (monitor scripts must live there) that runs the plugin's `skills/wiki-jobs/scripts/watch.py --state <profile>/cron/wiki_ingest_watch.state`, with `workdir` set to the wiki folder. Ticks with unchanged output cost no agent run. A monitor job's first tick always runs the agent (baseline).
- Quiet runs: add the `wiki-jobs` reporting sentence to both prompts, so a run replies `[SILENT]` unless something needs the user's manual action. `[SILENT]` delivers nothing anywhere. Without it, every lint run posts (about 24 a day).
- Delivery: findings that need manual action go to the Hermes Inbox and the user's messaging channels. Set `--deliver inbox,all` on both jobs. `inbox` files the run in the profile's Inbox (Desktop and Web), and `all` sends to every platform with a home channel. A platform without a home channel is skipped, so either run `/sethome` in that chat once, or add it explicitly (`inbox,all,<platform>:<chat_id>`; duplicates are merged). Check with `hermes cron list` (Deliver line) and `hermes cron runs <job_id>` (`delivery=delivered`). Pitfall: `all` also picks up a leftover home channel of a platform that is no longer enabled, and the run then shows `NOT delivered`. In that case, list the targets explicitly instead (`inbox,telegram,<platform>:<chat_id>`). Leave `--failure-deliver` unset so failed runs reach the same places.
- Local model for the lint: `hermes cron edit <job_id> --provider ollama --model <model>` once ollama is set up (see `SETUP.md` §5). The model needs tool calling.
- The lint row's mode label says "scheduled" even for a manual `run`. That's cosmetic.

## Config
- File tools refuse to edit Hermes `config.yaml`. Use `hermes [-p <agent>] config set <key> <value>`, then check with `config get`. With no `-p` it acts on the active profile (`hermes config path` shows which).
- Plugin settings (`wiki_path`, `recall`, `first_turn_hint`, limits, `recall_in_cron`): `hermes [-p <agent>] plugins config second-brain`. `$BRAIN_WIKI_PATH` only works when it's set in the process that runs the agent (the gateway), so prefer `wiki_path`.
- Check: `hermes [-p <agent>] second-brain status` (wiki folder, pages, inbox), `hermes second-brain recall "<question>"` (shows what auto-recall would add).
- Change only the profile the user names. Each agent (profile) has its own plugins, config, cron and skills.

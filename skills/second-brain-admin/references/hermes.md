# Hermes specifics

## Cron jobs for the wiki
- List first, so you don't create duplicates: `hermes cron list` (or the `cronjob` tool's `list`).
- Create each job with the `wiki-jobs` scheduler prompt, the absolute wiki path, and the name "Hermes on <machine>". Set `workdir` to the wiki folder, `timezone: Australia/Sydney`, `catch_up: true`, and cron syntax.
- Change a cadence by updating the existing job (schedule and name), not by creating a new one. Then update the docs listed in the skill's table and log `setup | scheduler: …`.
- `ingest-pending` runs in monitor mode: schedule `*/5 * * * *` and `--monitor-script` pointing at a wrapper in the profile's `scripts/` folder (monitor scripts must live there) that runs the plugin's `skills/wiki-jobs/scripts/watch.py --state <profile>/cron/wiki_ingest_watch.state`, with `workdir` set to the wiki folder. Ticks with unchanged output cost no agent run. A monitor job's first tick always runs the agent (baseline).
- Quiet hourly lint: add to its prompt *"If the run changed nothing, found 0 errors and 0 warnings, and added nothing to open questions, or was skipped because the wiki was busy, reply with exactly [SILENT]."* Otherwise every run posts to the user's inbox (about 24 a day).
- Local model for the lint: `hermes cron edit <job_id> --provider ollama --model <model>` once ollama is set up (see `SETUP.md` §5). The model needs tool calling.
- The lint row's mode label says "scheduled" even for a manual `run`. That's cosmetic.

## Config
- File tools refuse to edit Hermes `config.yaml`. Use `hermes [-p <agent>] config set <key> <value>`, then check with `config get`. With no `-p` it acts on the active profile (`hermes config path` shows which).
- Plugin settings (`wiki_path`, `recall`, `first_turn_hint`, limits, `recall_in_cron`): `hermes [-p <agent>] plugins config second-brain`. `$BRAIN_WIKI_PATH` only works when it's set in the process that runs the agent (the gateway), so prefer `wiki_path`.
- Check: `hermes [-p <agent>] second-brain status` (wiki folder, pages, inbox), `hermes second-brain recall "<question>"` (shows what auto-recall would add).
- Change only the profile the user names. Each agent (profile) has its own plugins, config, cron and skills.

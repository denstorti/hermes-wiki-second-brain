---
name: wiki-capture
description: Save something worth remembering to the user's 2nd Brain as an inbox note. Use when the user says "remember…", "save this", "add to my wiki/brain", or when a conversation settles a decision, date, plan, preference, status change, new person or project that future sessions should know.
---

# Capture a note for the wiki

> **Paths.** The wiki root is the synced `2nd_Brain` folder that holds `AGENTS.md`, `wiki/` and `raw/` (`$BRAIN_WIKI_PATH` when set).

Any agent, in any client, can capture. Only the ingest (the `wiki-ingest` skill, or the scheduled `ingest-pending` job) turns notes into wiki pages, so capturing never edits `wiki/` and never collides with another agent.

## When
- **The user asks:** "remember…", "save this", "note that…", "add it to my wiki/brain". Always capture.
- **The conversation settles something durable:** a decision, a date or appointment, a plan or its change, a preference, a status change (booked, paid, cancelled, done), a new person, project or contact detail, a lesson learned. Capture once, at the point it's settled, without asking. Tell the user in one line what you saved.
- **Not:** chit-chat, guesses, half-made plans still being discussed, things the wiki already says unchanged (check the recall excerpts or search first), agent/tool notes (those go to the agent's own memory), and never secrets (passwords, tokens, API keys, card numbers).
- **Project documents are not captures.** A plan, spec, PRD, task list or decision record for a project goes straight into that project's folder, `wiki/projects/<project>/` (see "Project documents" in `AGENTS.md`). Capture only the decision or status change it settles, so the project's summary page gets updated.

## How
**Hermes with the second-brain plugin:** call the `wiki_capture` tool (`title`, `note`, optional `about` and `source`). It names the file, adds the header and redacts anything that looks like a secret.

**Any other client:** create a new file `raw/inbox/YYYY-MM-DD-HHMM-<few-words>.md` (local time; never overwrite or edit an existing raw file):

```
---
type: inbox-note
captured: 2026-12-11 19:05 AEDT
by: <agent> (<client>) on <machine>
about: [car, Alex Example]
---
# Car service moved to March

- The car's annual service moved from Tue 15 Dec 2026 to Tue 9 Mar 2027, 10:00, same garage. Alex Example drops it off.

Source: the user in chat
```

## Writing the note
- One topic per note; several short notes beat one long one.
- Self-contained facts, one per bullet: someone reading only this note must understand it. Name people fully the first time.
- Dates always with the year; events also with the weekday (`Tue 15 Dec 2026`).
- If it updates something earlier, say what changed ("was …, now …").
- Mark anything uncertain as "not confirmed". Don't infer health, money or family facts: write what was said.
- `source`: where it came from (the user in chat, an email, a document, a website).

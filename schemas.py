"""Tool schemas: what the model reads to decide when to search or save to the 2nd Brain."""

WIKI_SEARCH = {
    "name": "wiki_search",
    "description": (
        "Search the user's long-term memory (2nd Brain wiki). It covers their people, family, "
        "health, home, finances, interests, work, side projects, plans, past decisions and "
        "preferences. Use it before asking the user something the wiki may already know, and before "
        "answering anything personal. Returns matching wiki sections with file paths; read the full "
        "pages for detail. Keyword search: pass the words the wiki would use (e.g. 'kcal protein "
        "macros', not 'what should I eat'). For a full researched answer, load the "
        "second-brain:wiki-query skill."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Keywords or a short question."},
            "limit": {"type": "integer", "description": "Max sections to return (default 6, max 15)."},
        },
        "required": ["query"],
    },
}

WIKI_CAPTURE = {
    "name": "wiki_capture",
    "description": (
        "Save to the user's long-term memory (2nd Brain wiki). Call it when the user says "
        "'remember…', 'save this', 'add to my wiki/brain', or when the conversation settles something "
        "worth knowing in future sessions: a decision, a date or appointment, a plan, a preference, "
        "a status change, a new person or project, a lesson learned. Prefer this over the built-in "
        "memory tool for facts about the user's life, family, work and projects (keep the memory tool "
        "for agent/environment notes). Skip chit-chat, guesses, anything already in the wiki "
        "unchanged, and secrets (never save passwords, tokens or keys). The note lands in "
        "raw/inbox/ and the scheduled ingest files it into the wiki; don't edit wiki/ pages yourself "
        "for this. Tell the user briefly what you saved."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "A few words naming the note, e.g. 'Car service moved to March'."},
            "note": {
                "type": "string",
                "description": (
                    "Self-contained markdown facts, one per bullet. Full dates with the year (and "
                    "weekday for events: 'Tue 15 Dec 2026'). Name people fully the first time. Say "
                    "what changed if it updates something earlier. Mark anything uncertain as "
                    "'not confirmed'."
                ),
            },
            "about": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional: people, projects or topics it concerns (e.g. 'Alex Example', 'car insurance').",
            },
            "source": {
                "type": "string",
                "description": "Optional: where it came from, e.g. 'the user in chat' or 'email from the garage, 10 Dec 2026'.",
            },
        },
        "required": ["title", "note"],
    },
}

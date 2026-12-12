#!/usr/bin/env python3
"""Claude Code / Claude Desktop hooks for the second-brain plugin. Standard library only.

  claude_hook.py session-start   one-line reminder that the 2nd Brain exists (SessionStart)
  claude_hook.py prompt          matching wiki excerpts for the prompt (UserPromptSubmit)

Reads the hook's JSON on stdin and prints a JSON object with additionalContext, or nothing.
Never fails a turn: any problem (no wiki on this machine, bad input) prints nothing, exits 0.
The wiki folder comes from $BRAIN_WIKI_PATH or the usual iCloud / Google Drive locations.
"""
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[1]

HINT = (
    "The user's long-term memory is their 2nd Brain wiki at {root}. For anything about their life, "
    "people, work, plans or past decisions, check it first (wiki-query skill). When something "
    "worth remembering is settled, or they say \"remember\", save it with the wiki-capture skill."
)


def load_wiki():
    spec = importlib.util.spec_from_file_location("second_brain_wiki", PLUGIN_ROOT / "wiki.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["second_brain_wiki"] = mod
    spec.loader.exec_module(mod)
    return mod


def emit(event, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))


def seen_file(session_id):
    key = hashlib.sha1(session_id.encode()).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / f"second-brain-recall-{key}.json"


def fresh_keys(session_id, keys):
    """Keys not injected yet in this session (tracked in a small temp file)."""
    if not session_id:
        return keys
    path = seen_file(session_id)
    try:
        seen = set(json.loads(path.read_text()))
    except (OSError, ValueError):
        seen = set()
    fresh = [k for k in keys if k not in seen]
    try:
        path.write_text(json.dumps(sorted(seen | set(fresh))))
    except OSError:
        pass
    return fresh


def recall(wiki, root, prompt, session_id, max_hits=3, max_chars=2400):
    hits = wiki.index_for(root).search(prompt, limit=max_hits, strict=True)
    keyed = {f'{h["path"]}#{h["section"]}': h for h in hits}
    fresh = fresh_keys(session_id, list(keyed))
    if not fresh:
        return None
    out = [
        "Possibly relevant excerpts from the user's 2nd Brain wiki, auto-matched to this prompt "
        "(ignore them if off-topic). Paths are relative to " + str(root) + ". For a fuller answer "
        "use the wiki-query skill; save new lasting facts with wiki-capture."
    ]
    used = len(out[0])
    for i, key in enumerate(fresh, 1):
        h = keyed[key]
        where = h["path"] + (f' › {h["section"]}' if h["section"] else "")
        block = f"\n[{i}] {where}\n{h['excerpt'].strip()}"
        if used + len(block) > max_chars:
            room = max_chars - used - len(where) - 10
            if room < 200:
                break
            block = f"\n[{i}] {where}\n{h['excerpt'].strip()[:room].rstrip()}…"
        out.append(block)
        used += len(block)
    return "\n".join(out) if len(out) > 1 else None


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "prompt"
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        data = {}
    if os.environ.get("SECOND_BRAIN_RECALL", "1") == "0":
        return
    wiki = load_wiki()
    root = wiki.resolve_root()
    if root is None:
        return
    if mode == "session-start":
        emit("SessionStart", HINT.format(root=root))
        return
    prompt = str(data.get("prompt") or "")
    stripped = prompt.strip()
    if len(stripped) < 4 or stripped.startswith("/"):
        return
    text = recall(wiki, root, prompt, str(data.get("session_id") or ""))
    if text:
        emit("UserPromptSubmit", text)


if __name__ == "__main__":
    try:
        main()
    except Exception:          # a memory hook must never block or break a prompt
        pass
    sys.exit(0)

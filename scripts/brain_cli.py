#!/usr/bin/env python3
"""JSON command line over wiki.py, for clients that can't import the plugin (OpenClaw's plugin
shells out to this). Standard library only.

  brain_cli.py status                          wiki root, page count, inbox size
  brain_cli.py search   < {"query": "...", "limit": 6}
  brain_cli.py capture  < {"title": "...", "note": "...", "about": [...], "source": "...", "by": "..."}
  brain_cli.py recall   < {"prompt": "...", "exclude": ["path#section", ...], "max_hits": 3, "max_chars": 2400}

Every command prints one JSON object on stdout and exits 0; problems are reported as
{"error": ...}. The wiki folder is `--wiki-path`, else $BRAIN_WIKI_PATH, else the usual
locations (see wiki.CANDIDATES).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[1]

NO_ROOT = {
    "error": "2nd Brain wiki folder not found on this machine.",
    "fix": "Set wiki_path in the plugin config or $BRAIN_WIKI_PATH. "
           "The folder must contain AGENTS.md and wiki/.",
}


def load_wiki():
    spec = importlib.util.spec_from_file_location("second_brain_wiki", PLUGIN_ROOT / "wiki.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["second_brain_wiki"] = mod      # dataclasses look the module up while exec runs
    spec.loader.exec_module(mod)
    return mod


def read_args() -> dict:
    raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def cmd_status(wiki, root, args) -> dict:
    inbox = root / "raw" / "inbox"
    idx = wiki.index_for(root)
    idx.refresh()
    return {
        "root": str(root),
        "pages": len({c.rel for c in idx.chunks}),
        "sections": len(idx.chunks),
        "inbox": len(list(inbox.glob("*.md"))) if inbox.is_dir() else 0,
    }


def cmd_search(wiki, root, args) -> dict:
    query = str(args.get("query", "")).strip()
    if not query:
        return {"error": "query is required"}
    limit = max(1, min(int(args.get("limit", 6) or 6), 15))
    hits = wiki.index_for(root).search(query, limit=limit)
    for h in hits:
        h["file"] = str(root / h["path"])
    return {
        "root": str(root),
        "results": hits,
        "note": "Keyword search over wiki/ sections. Open the pages for the full context; an empty "
                "result means no page uses these words, not that the wiki can't know (try the words "
                "the wiki would use, or read wiki/index.md).",
    }


def cmd_capture(wiki, root, args) -> dict:
    title = str(args.get("title", "")).strip()
    note = str(args.get("note", "")).strip()
    if not title or not note:
        return {"error": "title and note are required"}
    about = args.get("about") or []
    if isinstance(about, str):
        about = about.replace(";", ",").split(",")
    source = str(args.get("source", "")).strip() or "Conversation with the user"
    clean_title, clean_note = wiki.redact_secrets(title), wiki.redact_secrets(note)
    redacted = (clean_title, clean_note) != (title, note)
    by = str(args.get("by", "")).strip() or f"agent on {wiki.machine_name()}"
    path = wiki.capture(root, clean_title, clean_note, about=list(about), by=by, source=source)
    out = {
        "saved": str(path),
        "relative": path.relative_to(root).as_posix(),
        "next": "The scheduled ingest-pending job files it into the wiki pages; nothing else to do.",
    }
    if redacted:
        out["warning"] = "Something that looked like a secret was redacted before saving."
    return out


def cmd_recall(wiki, root, args) -> dict:
    prompt = str(args.get("prompt", ""))
    stripped = prompt.strip()
    if len(stripped) < 4 or stripped.startswith("/"):
        return {"context": None, "keys": []}
    max_hits = int(args.get("max_hits", 3) or 3)
    max_chars = int(args.get("max_chars", 2400) or 2400)
    exclude = {str(k) for k in (args.get("exclude") or [])}
    hits = wiki.index_for(root).search(prompt, limit=max_hits, strict=True)
    keyed = {f'{h["path"]}#{h["section"]}': h for h in hits}
    fresh = [k for k in keyed if k not in exclude]
    if not fresh:
        return {"context": None, "keys": []}
    lines = [
        "<second-brain-recall>",
        "Possibly relevant excerpts from the user's 2nd Brain wiki, auto-matched to this message "
        "(ignore them if off-topic; don't mention this block unless useful). "
        f"Wiki root: {root}. For a fuller answer load the wiki-query skill; "
        "save new lasting facts with wiki_capture.",
    ]
    used = sum(len(x) for x in lines)
    shown = []
    for i, key in enumerate(fresh, 1):
        h = keyed[key]
        where = h["path"] + (f' › {h["section"]}' if h["section"] else "")
        block = f"\n[{i}] {where}\n{h['excerpt'].strip()}"
        if used + len(block) > max_chars:
            room = max_chars - used - len(where) - 10
            if room < 200:
                break
            block = f"\n[{i}] {where}\n{h['excerpt'].strip()[:room].rstrip()}…"
        lines.append(block)
        shown.append(key)
        used += len(block)
    lines.append("</second-brain-recall>")
    return {"context": "\n".join(lines) if shown else None, "keys": shown}


COMMANDS = {"status": cmd_status, "search": cmd_search, "capture": cmd_capture, "recall": cmd_recall}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=sorted(COMMANDS))
    ap.add_argument("--wiki-path", default="", help="wiki folder (default: $BRAIN_WIKI_PATH, then the usual locations)")
    ns = ap.parse_args(argv)
    try:
        wiki = load_wiki()
        root = wiki.resolve_root(ns.wiki_path or None)
        if root is None:
            out = NO_ROOT
        else:
            out = COMMANDS[ns.command](wiki, root, read_args() if ns.command != "status" else {})
    except Exception as exc:      # report, never crash the caller
        out = {"error": f"{ns.command} failed: {exc}"}
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

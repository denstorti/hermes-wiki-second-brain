"""second-brain: a personal 2nd Brain (LLM Wiki) as long-term memory for every Hermes agent.

- Recall: a ``pre_llm_call`` hook searches the wiki for each message and adds the matching
  excerpts to that turn (nothing is added when nothing matches).
- Capture: the ``wiki_capture`` tool writes a note to ``raw/inbox/``; the scheduled
  ``ingest-pending`` job files it into wiki pages.
- Skills: ``second-brain:wiki-query|wiki-ingest|wiki-lint|wiki-jobs|wiki-capture|second-brain-admin``.

The wiki content is not part of this plugin; point it at the synced folder with the
``wiki_path`` setting or ``$BRAIN_WIKI_PATH`` (common iCloud / Google Drive paths are found
automatically).
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Optional

from . import schemas
from . import wiki

logger = logging.getLogger(__name__)

_PLUGIN_DIR = Path(__file__).resolve().parent
_ctx: Any = None
_seen: "OrderedDict[str, set]" = OrderedDict()   # session_id -> excerpt keys already injected
_seen_lock = threading.Lock()
_MAX_SESSIONS = 256


# --------------------------------------------------------------------------- settings

def _setting(key: str, default: Any) -> Any:
    try:
        value = _ctx.get_config(key, default=default) if _ctx is not None else default
    except Exception:
        value = default
    return default if value is None else value


def _root() -> Optional[Path]:
    return wiki.resolve_root(_setting("wiki_path", "") or None)


def _agent_name(kwargs: dict) -> str:
    home = os.environ.get("HERMES_HOME", "")
    profile = "default"
    if home:
        p = Path(home)
        if p.parent.name == "profiles":
            profile = p.name
    platform = ""
    agent = kwargs.get("parent_agent")
    if agent is not None:
        platform = getattr(agent, "platform", "") or ""
    where = f", {platform}" if platform else ""
    return f"Hermes ({profile}{where}) on {wiki.machine_name()}"


# --------------------------------------------------------------------------- recall hook

def _flatten(message: Any) -> str:
    if isinstance(message, str):
        return message
    if isinstance(message, list):
        parts = []
        for part in message:
            if isinstance(part, dict) and part.get("type") in ("text", "input_text"):
                parts.append(str(part.get("text", "")))
            elif isinstance(part, str):
                parts.append(part)
        return "\n".join(parts)
    return ""


def _trivial(text: str) -> bool:
    try:
        from agent.memory_provider import is_trivial_prompt
        return is_trivial_prompt(text)
    except Exception:
        stripped = text.strip()
        return not stripped or stripped.startswith("/") or len(stripped) < 4


def _remember(session_id: str, keys: list[str]) -> list[str]:
    """Return the keys not injected yet in this session, and mark them."""
    if not session_id:
        return keys
    with _seen_lock:
        seen = _seen.get(session_id)
        if seen is None:
            seen = _seen[session_id] = set()
            while len(_seen) > _MAX_SESSIONS:
                _seen.popitem(last=False)
        else:
            _seen.move_to_end(session_id)
        fresh = [k for k in keys if k not in seen]
        seen.update(fresh)
        return fresh


def build_recall(text: str, root: Path, *, max_hits: int = 3, max_chars: int = 2400,
                 session_id: str = "") -> Optional[str]:
    hits = wiki.index_for(root).search(text, limit=max_hits, strict=True)
    if not hits:
        return None
    keyed = {f'{h["path"]}#{h["section"]}': h for h in hits}
    fresh = _remember(session_id, list(keyed))
    if not fresh:
        return None
    lines = [
        "<second-brain-recall>",
        "Possibly relevant excerpts from the user's 2nd Brain wiki, auto-matched to this message "
        "(ignore them if off-topic; don't mention this block unless useful). "
        f"Wiki root: {root}. For a fuller answer load the second-brain:wiki-query skill; "
        "save new lasting facts with wiki_capture.",
    ]
    used = sum(len(x) for x in lines)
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
        used += len(block)
    lines.append("</second-brain-recall>")
    return "\n".join(lines)


FIRST_TURN_HINT = (
    "<second-brain>The user's long-term memory is their 2nd Brain wiki. Check it (wiki_search, or the "
    "second-brain:wiki-query skill) before asking them something it may know; save lasting facts, "
    "decisions and dates with wiki_capture, and always when they say \"remember\".</second-brain>"
)


def _on_pre_llm_call(session_id: str = "", user_message: Any = None, platform: str = "",
                     is_first_turn: bool = False, **kwargs) -> Optional[dict]:
    try:
        if not bool(_setting("recall", True)):
            return None
        if (platform or "") == "cron" and not bool(_setting("recall_in_cron", False)):
            return None
        root = _root()
        if root is None:
            return None
        parts = []
        if is_first_turn and bool(_setting("first_turn_hint", True)):
            parts.append(FIRST_TURN_HINT)
        text = _flatten(user_message)
        if not _trivial(text):
            context = build_recall(
                text, root,
                max_hits=int(_setting("recall_max_hits", 3)),
                max_chars=int(_setting("recall_max_chars", 2400)),
                session_id=session_id or "",
            )
            if context:
                parts.append(context)
        return {"context": "\n\n".join(parts)} if parts else None
    except Exception as exc:                      # recall must never break a turn
        logger.warning("second-brain recall failed: %s", exc)
        return None


# --------------------------------------------------------------------------- tools

def _no_root() -> str:
    return json.dumps({
        "error": "2nd Brain wiki folder not found on this machine.",
        "fix": "Set it with `hermes plugins config second-brain` (wiki_path) or $BRAIN_WIKI_PATH. "
               "The folder must contain AGENTS.md and wiki/.",
    })


def wiki_search(args: dict, **kwargs) -> str:
    try:
        root = _root()
        if root is None:
            return _no_root()
        query = str(args.get("query", "")).strip()
        if not query:
            return json.dumps({"error": "query is required"})
        limit = max(1, min(int(args.get("limit", 6) or 6), 15))
        hits = wiki.index_for(root).search(query, limit=limit)
        for h in hits:
            h["file"] = str(root / h["path"])
        return json.dumps({
            "root": str(root),
            "results": hits,
            "note": "Keyword search over wiki/ sections. Open the pages for the full context; "
                    "an empty result means no page uses these words, not that the wiki can't know "
                    "(try the words the wiki would use, or read wiki/index.md).",
        }, ensure_ascii=False)
    except Exception as exc:
        return json.dumps({"error": f"wiki_search failed: {exc}"})


def wiki_capture(args: dict, **kwargs) -> str:
    try:
        root = _root()
        if root is None:
            return _no_root()
        title = str(args.get("title", "")).strip()
        note = str(args.get("note", "")).strip()
        if not title or not note:
            return json.dumps({"error": "title and note are required"})
        about = args.get("about") or []
        if isinstance(about, str):
            about = [a for a in re.split(r"[,;]", about)]
        source = str(args.get("source", "")).strip() or "Conversation with the user"
        redacted = False
        if _ctx is not None and hasattr(_ctx, "redact_text"):
            clean_note = _ctx.redact_text(note, force=True)
            clean_title = _ctx.redact_text(title, force=True)
            redacted = clean_note != note or clean_title != title
            note, title = clean_note, clean_title
        path = wiki.capture(root, title, note, about=list(about), by=_agent_name(kwargs),
                            source=source)
        out = {
            "saved": str(path),
            "relative": path.relative_to(root).as_posix(),
            "next": "The scheduled ingest-pending job files it into the wiki pages; nothing else to do.",
        }
        if redacted:
            out["warning"] = "Something that looked like a secret was redacted before saving."
        return json.dumps(out)
    except Exception as exc:
        return json.dumps({"error": f"wiki_capture failed: {exc}"})


def _available() -> bool:
    try:
        return _root() is not None
    except Exception:
        return False


# --------------------------------------------------------------------------- CLI

def _cli(args) -> None:
    sub = getattr(args, "brain_command", None) or "status"
    root = _root()
    if sub == "status":
        print(f"wiki root : {root or 'NOT FOUND (set wiki_path or $BRAIN_WIKI_PATH)'}")
        if root:
            idx = wiki.index_for(root)
            idx.refresh()
            inbox = root / "raw" / "inbox"
            pending = len(list(inbox.glob("*.md"))) if inbox.is_dir() else 0
            print(f"indexed   : {len({c.rel for c in idx.chunks})} pages, {len(idx.chunks)} sections")
            print(f"inbox     : {pending} note(s) in raw/inbox")
        print(f"recall    : {'on' if _setting('recall', True) else 'off'}")
        return
    if root is None:
        print("wiki root not found")
        return
    query = " ".join(getattr(args, "query", []) or [])
    if sub == "search":
        for h in wiki.index_for(root).search(query, limit=8):
            print(f'{h["score"]:6.2f}  {h["path"]} › {h["section"]}  {h["matched"]}')
    elif sub == "recall":
        print(build_recall(query, root) or "(nothing would be injected)")


def _cli_setup(subparser) -> None:
    subs = subparser.add_subparsers(dest="brain_command")
    subs.add_parser("status", help="Show the wiki folder and index status")
    s = subs.add_parser("search", help="Search the wiki")
    s.add_argument("query", nargs="+")
    r = subs.add_parser("recall", help="Show what auto-recall would inject for a message")
    r.add_argument("query", nargs="+")
    subparser.set_defaults(func=_cli)


# --------------------------------------------------------------------------- registration

def _frontmatter_description(skill_md: Path) -> str:
    try:
        text = skill_md.read_text(encoding="utf-8")
    except OSError:
        return ""
    m = re.search(r"\A---\n(.*?)\n---", text, re.S)
    if not m:
        return ""
    d = re.search(r"^description:\s*(.+)$", m.group(1), re.M)
    return d.group(1).strip().strip('"') if d else ""


def register(ctx) -> None:
    global _ctx
    _ctx = ctx

    skills_dir = _PLUGIN_DIR / "skills"
    for child in sorted(skills_dir.iterdir()) if skills_dir.is_dir() else []:
        skill_md = child / "SKILL.md"
        if child.is_dir() and skill_md.exists():
            ctx.register_skill(child.name, skill_md, description=_frontmatter_description(skill_md))

    ctx.register_tool(name="wiki_search", toolset="second-brain", schema=schemas.WIKI_SEARCH,
                      handler=wiki_search, check_fn=_available, emoji="🧠",
                      description="Search the user's 2nd Brain wiki")
    ctx.register_tool(name="wiki_capture", toolset="second-brain", schema=schemas.WIKI_CAPTURE,
                      handler=wiki_capture, check_fn=_available, emoji="🧠",
                      description="Save a note to the user's 2nd Brain inbox")

    ctx.register_hook("pre_llm_call", _on_pre_llm_call)

    if hasattr(ctx, "register_cli_command"):
        ctx.register_cli_command(name="second-brain", help="The 2nd Brain wiki (status, search, recall)",
                                 setup_fn=_cli_setup, handler_fn=_cli)

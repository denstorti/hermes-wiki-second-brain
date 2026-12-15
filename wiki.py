"""Wiki access for the second-brain plugin: find the wiki folder, search it, capture notes.

Standard library only. The wiki content is NOT in this repo: it lives in a synced folder
(iCloud, Google Drive for desktop) that holds AGENTS.md, wiki/ and raw/.
"""
from __future__ import annotations

import datetime as _dt
import glob
import math
import os
import platform as _platform
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

ENV_VAR = "BRAIN_WIKI_PATH"

# Checked in order when neither the plugin setting nor $BRAIN_WIKI_PATH names the folder.
CANDIDATES = (
    "~/Library/Mobile Documents/com~apple~CloudDocs/2nd_Brain",
    "~/Library/Mobile Documents/com~apple~CloudDocs/*/2nd_Brain",
    "~/Library/CloudStorage/GoogleDrive-*/My Drive/2nd_Brain",
    "~/Library/CloudStorage/GoogleDrive-*/My Drive/*/2nd_Brain",
    "~/Google Drive/My Drive/2nd_Brain",
    "~/Google Drive/My Drive/*/2nd_Brain",
    "~/2nd_Brain",
)


# --------------------------------------------------------------------------- locate the wiki

def is_wiki_root(path: Path) -> bool:
    return (path / "AGENTS.md").is_file() and (path / "wiki").is_dir()


def resolve_root(configured: Optional[str] = None) -> Optional[Path]:
    """The wiki folder: plugin setting, then $BRAIN_WIKI_PATH, then the usual sync locations."""
    for raw in (configured, os.environ.get(ENV_VAR)):
        if raw and str(raw).strip():
            p = Path(os.path.expandvars(os.path.expanduser(str(raw).strip())))
            return p if is_wiki_root(p) else None
    for pattern in CANDIDATES:
        for hit in sorted(glob.glob(os.path.expanduser(pattern))):
            p = Path(hit)
            if is_wiki_root(p):
                return p
    return None


# --------------------------------------------------------------------------- text helpers

STOPWORDS = set("""
a about above after again against all also am an and any are as at be because been before being below
between both but by can could did do does doing done down during each few for from further get gets got had
has have having he her here hers herself him himself his how i if in into is it its itself just let like
make made me might more most must my myself need no nor not now of off ok okay on once only or other our
ours ourselves out over own please same say says said she should so some such than thank thanks that the
their theirs them themselves then there these they this those through to too under until up us very want
was we were what when where which while who whom whose why will with would yes yet you your yours yourself
yourselves tell know think help really still well much many one two also thing things something anything
use using used new show find look give take put way going go come lot sure right
write rewrite fix add change update check try send read open create start stop continue explain summarise
summarize summary run build implement review describe draft improve remind
good great nice cool perfect awesome fine looks look sounds seems done
hi hey oh ah id vs re ie eg im ve ll
de da do das dos e o os as um uma uns umas para por com em no na nos nas que se nao sim eu meu minha meus
minhas voce ele ela eles elas isso esse essa este esta como mais mas ou ao aos pelo pela qual quando onde
""".split())

_WORD = re.compile(r"[a-z0-9]+")
_POSSESSIVE = re.compile(r"['\u2019]s\b")


def fold(text: str) -> str:
    """Lowercase and strip accents (Trevisão -> trevisao)."""
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def tokens(text: str) -> list[str]:
    out = []
    for w in _WORD.findall(_POSSESSIVE.sub("", fold(text))):
        if len(w) < 2 or w in STOPWORDS or (w.isdigit() and len(w) < 4):
            continue
        out.append(stem(w))
    return out


def _strip_noise(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)          # code blocks
    text = re.sub(r"https?://\S+", " ", text)                    # urls
    text = re.sub(r"<!-- backlinks:start -->.*?<!-- backlinks:end -->", " ", text, flags=re.S)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)          # markdown links -> label
    return text


# --------------------------------------------------------------------------- index

@dataclass
class Chunk:
    rel: str            # wiki/people/alex-example.md
    page_title: str
    heading: str        # section heading ('' for the intro)
    text: str           # section body (cleaned)
    tf: dict = field(default_factory=dict)
    length: int = 0
    title_terms: frozenset = frozenset()


_SKIP_PAGES = {"wiki/log.md", "wiki/lint-log.md"}
_NO_RECALL = {"wiki/index.md"}   # a catalogue: fine for wiki_search, noise in auto-recall
_SECTION = re.compile(r"^(#{1,4})\s+(.*)$", re.M)


def _parse_page(root: Path, path: Path) -> list[Chunk]:
    rel = path.relative_to(root).as_posix()
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    body = re.sub(r"\A---\n.*?\n---\n", "", raw, count=1, flags=re.S)
    body = _strip_noise(body)
    m = re.search(r"^#\s+(.+)$", body, re.M)
    title = m.group(1).strip() if m else path.stem.replace("-", " ")
    name_terms = set(tokens(title)) | set(tokens(path.stem.replace("-", " ")))

    parts: list[tuple[str, str]] = []
    last, heading = 0, ""
    for hm in _SECTION.finditer(body):
        parts.append((heading, body[last:hm.start()]))
        heading, last = hm.group(2).strip(), hm.end()
    parts.append((heading, body[last:]))

    chunks = []
    for heading, text in parts:
        text = text.strip()
        if heading == title:
            heading = ""
        if not text or heading.lower() in {"linked from", "superseded"}:
            continue
        toks = tokens(text) + tokens(heading) * 2 + list(name_terms) * 2
        tf: dict = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        chunks.append(Chunk(rel, title, heading, text, tf, len(toks), frozenset(name_terms)))
    return chunks


class WikiIndex:
    """In-memory BM25 index over wiki/ sections, rebuilt when any page changes."""

    def __init__(self, root: Path):
        self.root = root
        self.sig: tuple = ()
        self.chunks: list[Chunk] = []
        self.df: dict = {}
        self.page_df: dict = {}
        self.avg = 1.0
        self._lock = threading.Lock()

    def _signature(self) -> tuple:
        sig = []
        for d, _, files in os.walk(self.root / "wiki"):
            for f in files:
                if f.endswith(".md"):
                    p = os.path.join(d, f)
                    try:
                        st = os.stat(p)
                        sig.append((p, st.st_mtime_ns, st.st_size))
                    except OSError:
                        pass
        return tuple(sorted(sig))

    def refresh(self) -> None:
        with self._lock:
            sig = self._signature()
            if sig == self.sig:
                return
            chunks: list[Chunk] = []
            for p, _, _ in sig:
                path = Path(p)
                if path.relative_to(self.root).as_posix() in _SKIP_PAGES:
                    continue
                chunks.extend(_parse_page(self.root, path))
            df: dict = {}
            page_terms: dict = {}
            for c in chunks:
                for t in c.tf:
                    df[t] = df.get(t, 0) + 1
                page_terms.setdefault(c.rel, set()).update(c.tf)
            page_df: dict = {}
            for terms in page_terms.values():
                for t in terms:
                    page_df[t] = page_df.get(t, 0) + 1
            self.chunks, self.df, self.page_df, self.sig = chunks, df, page_df, sig
            self.avg = (sum(c.length for c in chunks) / len(chunks)) if chunks else 1.0

    def idf(self, term: str) -> float:
        n = len(self.chunks) or 1
        d = self.df.get(term, 0)
        return math.log(1 + (n - d + 0.5) / (d + 0.5))

    def search(self, query: str, limit: int = 5, *, strict: bool = False) -> list[dict]:
        """Ranked sections. strict=True applies the auto-recall relevance gate."""
        self.refresh()
        q_all = list(dict.fromkeys(tokens(_strip_noise(query))))
        if len(q_all) > 40:                               # long pastes: keep the most specific terms
            q_all = sorted(q_all, key=self.idf, reverse=True)[:40]
        q = [t for t in q_all if t in self.df]
        if not q or not self.chunks:
            return []
        # Words the wiki never uses count fully against coverage: "fix this React bug" is not
        # about the garden page that happens to say "fix".
        q_idf_total = sum(self.idf(t) for t in q_all)
        k1, b = 1.2, 0.75
        scored = []
        for c in self.chunks:
            matched = [t for t in q if t in c.tf]
            if not matched:
                continue
            s = 0.0
            for t in matched:
                f = c.tf[t]
                s += self.idf(t) * f * (k1 + 1) / (f + k1 * (1 - b + b * c.length / self.avg))
            coverage = sum(self.idf(t) for t in matched) / q_idf_total
            if strict:
                # Auto-recall gate: the message must really be about this section.
                if c.rel in _NO_RECALL:
                    continue
                named = any(t in c.title_terms for t in matched)     # the page's own name
                rare = any(self.page_df.get(t, 0) <= 3 for t in matched)
                if not ((named and coverage >= 0.25)
                        or (len(matched) >= 2 and coverage >= 0.4)
                        or (rare and coverage >= 0.35)
                        or coverage >= 0.8):
                    continue
                if s < 2.5:
                    continue
            scored.append((s, coverage, matched, c))
        scored.sort(key=lambda x: x[0], reverse=True)
        out, seen_pages = [], {}
        for s, cov, matched, c in scored:
            if seen_pages.get(c.rel, 0) >= 2:             # at most two sections per page
                continue
            seen_pages[c.rel] = seen_pages.get(c.rel, 0) + 1
            out.append({
                "path": c.rel,
                "page": c.page_title,
                "section": c.heading,
                "score": round(s, 2),
                "coverage": round(cov, 2),
                "matched": matched,
                "excerpt": excerpt(c, matched),
            })
            if len(out) >= limit:
                break
        return out


def excerpt(c: Chunk, matched: Iterable[str], max_chars: int = 600) -> str:
    """The section's lines that mention a matched term (whole section if short)."""
    text = c.text
    if len(text) <= max_chars:
        return text
    terms = set(matched)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    keep = [ln for ln in lines if terms & set(tokens(ln))] or lines
    out, n = [], 0
    for ln in keep:
        if n + len(ln) > max_chars:
            if not out:
                out.append(ln[:max_chars].rstrip() + "…")
            break
        out.append(ln)
        n += len(ln) + 1
    return "\n".join(out)


_INDEXES: dict = {}
_INDEXES_LOCK = threading.Lock()


def index_for(root: Path) -> WikiIndex:
    with _INDEXES_LOCK:
        idx = _INDEXES.get(str(root))
        if idx is None:
            idx = _INDEXES[str(root)] = WikiIndex(root)
        return idx


# --------------------------------------------------------------------------- capture

def slug(text: str, words: int = 6) -> str:
    parts = re.findall(r"[a-z0-9]+", fold(text))
    return "-".join(parts[:words]) or "note"


_SECRET_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\b(?:gh[pousr]|github_pat)_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/\-]{20,}=*"),
    re.compile(r"(?i)\b(?:password|passwd|pwd|secret|api[_ -]?key|token)\b\s*[:=]\s*\S+"),
)


def redact_secrets(text: str) -> str:
    """Replace anything that looks like a credential with [REDACTED] (best effort, for clients
    without their own redaction, e.g. OpenClaw; Hermes redacts through its plugin context)."""
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


def machine_name() -> str:
    return _platform.node().split(".")[0] or "unknown-machine"


def capture(root: Path, title: str, note: str, *, about: Optional[list] = None, by: str = "",
            source: str = "", now: Optional[_dt.datetime] = None) -> Path:
    """Write a new note to raw/inbox/YYYY-MM-DD-HHMM-<few-words>.md. Never overwrites."""
    now = (now or _dt.datetime.now()).astimezone()
    inbox = root / "raw" / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    base = f"{now:%Y-%m-%d-%H%M}-{slug(title)}"
    path = inbox / f"{base}.md"
    n = 2
    while path.exists():
        path = inbox / f"{base}-{n}.md"
        n += 1
    about_line = ", ".join(a.strip() for a in (about or []) if a and a.strip())
    lines = [
        "---",
        "type: inbox-note",
        f"captured: {now:%Y-%m-%d %H:%M %Z}".rstrip(),
        f"by: {by or 'unknown agent'}",
    ]
    if about_line:
        lines.append(f"about: [{about_line}]")
    lines += ["---", f"# {title.strip()}", "", note.strip(), ""]
    if source:
        lines += [f"Source: {source.strip()}", ""]
    with open(path, "x", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path

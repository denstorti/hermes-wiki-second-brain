#!/usr/bin/env python3
"""Health check for the LLM wiki. Standard library only.

  python3 <skills>/wiki-lint/scripts/lint.py                    report problems (exit 1 on errors)
  python3 <skills>/wiki-lint/scripts/lint.py --fix              also make citations clickable and refresh "Linked from" sections
  python3 <skills>/wiki-lint/scripts/lint.py --by "<agent>"     name who ran it in the execution log (default: $WIKI_AGENT or "unknown")
  python3 <skills>/wiki-lint/scripts/lint.py --no-log           don't append to wiki/lint-log.md (for tests)
  python3 <skills>/wiki-lint/scripts/lint.py --pending          list raw/ files not ingested yet (the ingest queue); no checks, no log

Run it from the wiki root (or set $BRAIN_WIKI_PATH). Every run appends one row to wiki/lint-log.md, so scheduled runs in any agent harness leave a record.

Never reads or writes outside wiki/ except to check that cited raw/ files exist and to scan raw/ for secrets.
"""
import datetime, os, re, sys

PROG = "lint"


def find_root(start):
    """The wiki root: $BRAIN_WIKI_PATH, else the nearest folder holding AGENTS.md and wiki/ above
    the current directory, else above this script (the old in-repo .agents/skills layout)."""
    def ok(d):
        return os.path.isfile(os.path.join(d, "AGENTS.md")) and os.path.isdir(os.path.join(d, "wiki"))
    env = os.environ.get("BRAIN_WIKI_PATH", "").strip()
    if env:
        env = os.path.abspath(os.path.expanduser(env))
        if ok(env):
            return env
        sys.exit("%s: $BRAIN_WIKI_PATH=%s has no AGENTS.md and wiki/" % (PROG, env))
    for base in (os.getcwd(), start):
        d = os.path.abspath(base)
        while True:
            if ok(d):
                return d
            if d == os.path.dirname(d):
                break
            d = os.path.dirname(d)
    sys.exit("%s: can't find the wiki root. Run from the 2nd_Brain folder or set $BRAIN_WIKI_PATH." % PROG)


ROOT = find_root(os.path.dirname(os.path.abspath(__file__)))
WIKI = os.path.join(ROOT, "wiki")
RAW = os.path.join(ROOT, "raw")
NO_BACKLINKS = {"index.md", "log.md", "lint-log.md"}
DOC_KINDS = ("plan", "spec", "prd", "tasks", "decision")       # project documents (type: doc)
DOC_STATUSES = ("draft", "active", "done", "superseded")
LINT_LOG = os.path.join(WIKI, "lint-log.md")
BL_START, BL_END = "<!-- backlinks:start -->", "<!-- backlinks:end -->"
MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
SECRETS = [
    r"sk-[A-Za-z0-9]{20,}", r"AKIA[0-9A-Z]{16}", r"gh[pous]_[A-Za-z0-9]{30,}", r"xox[abp]-[A-Za-z0-9-]{10,}",
    r"(?i)bearer\s+(?!\$|<|\[REDACTED)[A-Za-z0-9._-]{16,}",
    r"(?i)(password|passwd|api[_-]?key|secret|x-auth-token)\s*[:=]\s*[\"']?(?!\$|<|\[REDACTED)[^\s\"'`]{6,}",
]


def pages():
    for d, _, files in os.walk(WIKI):
        for f in sorted(files):
            if f.endswith(".md"):
                yield os.path.join(d, f)


def rel(p):
    return os.path.relpath(p, ROOT)


def strip_code(text):
    return re.sub(r"`[^`\n]*`", "", re.sub(r"```.*?```", "", text, flags=re.S))


def strip_backlinks(text):
    return re.sub(re.escape(BL_START) + r".*?" + re.escape(BL_END), "", text, flags=re.S)


def links_in(path, text):
    """Relative .md links from a page, resolved to absolute paths."""
    out = []
    for target in re.findall(r"\]\(([^)#\s]+\.md)\)", strip_code(text)):
        if "://" not in target:
            out.append(os.path.normpath(os.path.join(os.path.dirname(path), target)))
    return out


def citation_spans(text):
    """(start, end, body) for each `(src: …)`, matching parentheses so links inside don't end it early."""
    spans, i = [], 0
    while (i := text.find("(src: ", i)) != -1:
        depth, j = 0, i
        while j < len(text) and text[j] != "\n":
            depth += {"(": 1, ")": -1}.get(text[j], 0)
            if depth == 0:
                spans.append((i, j + 1, text[i + 6:j]))
                break
            j += 1
        i = j + 1 if depth == 0 else i + 6
    return spans


def citation_parts(body):
    """Split a citation body on ';' outside links. Returns (label, is_link) per part."""
    parts, depth, cur = [], 0, ""
    for ch in body:
        depth += {"(": 1, "[": 1, ")": -1, "]": -1}.get(ch, 0)
        if ch == ";" and depth == 0:
            parts.append(cur.strip()); cur = ""
        else:
            cur += ch
    parts.append(cur.strip())
    out = []
    for p in filter(None, parts):
        m = re.match(r"\[([^\]]+)\]\(.*\)$", p)
        out.append((m.group(1), True) if m else (p, False))
    return out


def citations_in(text):
    """Cited raw/ paths, from both plain `(src: raw/a; raw/b)` and linked `(src: [raw/a](...))` forms."""
    return [label for _, _, body in citation_spans(strip_code(text))
            for label, _ in citation_parts(body) if label != "same"]


def linkify_citations(path, text):
    """Make raw/ citations clickable, and replace `same` with the citation it refers to.
    `same` only means something until the next edit above it, so it never stays on disk after --fix."""
    out, last, previous = [], 0, None
    for start, end, body in citation_spans(text):
        parts = []
        for label, linked in citation_parts(body):
            if label == "same":
                if previous is None:          # nothing above to refer to: leave it for a person to fix
                    parts.append("same")
                else:
                    parts.extend(p for p in previous if p not in parts)
                continue
            if not linked and label.startswith("raw/") and os.path.exists(os.path.join(ROOT, label)):
                href = os.path.relpath(os.path.join(ROOT, label), os.path.dirname(path)).replace(os.sep, "/")
                label = f"[{label}](<{href}>)" if " " in href else f"[{label}]({href})"
            elif linked:
                label = _original(body, label)
            if label not in parts:
                parts.append(label)
        if "same" not in parts:
            previous = parts
        out.append(text[last:start] + "(src: " + "; ".join(parts) + ")")
        last = end
    return "".join(out) + text[last:]


def _original(body, label):
    """Return an already-linked part exactly as written."""
    m = re.search(r"\[" + re.escape(label) + r"\]\((?:<[^>]*>|[^)]*)\)", body)
    return m.group(0) if m else label


def covered_sources(texts):
    """Every raw/ path the wiki refers to: frontmatter `sources:` lists plus inline citations."""
    covered = set()
    for t in texts.values():
        m = re.search(r"^sources:\s*\[(.*?)\]\s*$", t, flags=re.M)
        if m:
            covered.update(s.strip() for s in m.group(1).split(",") if s.strip().startswith("raw/"))
        covered.update(c for c in citations_in(strip_backlinks(t)) if c.startswith("raw/"))
    return covered


def pending_raw(texts):
    """raw/ files no wiki page refers to. A folder listed in `sources:` covers its files, except raw/inbox/:
    each inbox note must be cited on its own, so a new note always shows up as pending."""
    covered = covered_sources(texts)
    folders = [c for c in covered if c.endswith("/") and not c.startswith("raw/inbox")]
    pending = []
    for d, dirs, files in os.walk(RAW):
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for f in sorted(files):
            if f.startswith(".") or f.startswith("Icon"):
                continue
            path = os.path.relpath(os.path.join(d, f), ROOT).replace(os.sep, "/")
            if path not in covered and not any(path.startswith(fd) for fd in folders):
                pending.append(path)
    return sorted(pending)


def doc_problems(path, text):
    """A project document (type: doc) sits in wiki/projects/<project>/, names that project, a known kind
    and status, and its project has a summary page wiki/projects/<project>.md."""
    parts = os.path.relpath(path, WIKI).split(os.sep)
    if len(parts) < 3 or parts[0] != "projects":
        return [f"{rel(path)}: doc pages belong in wiki/projects/<project>/"]
    slug = parts[1]
    fm = re.match(r"---\n(.*?)\n---", text, flags=re.S)
    meta = dict(re.findall(r"^(\w+):\s*(.*?)\s*$", fm.group(1), flags=re.M)) if fm else {}
    out = []
    if meta.get("kind") not in DOC_KINDS:
        out.append(f"{rel(path)}: doc kind must be one of {', '.join(DOC_KINDS)}")
    if meta.get("project") != slug:
        out.append(f"{rel(path)}: doc project must be '{slug}' (its folder)")
    if meta.get("status") not in DOC_STATUSES:
        out.append(f"{rel(path)}: doc status must be one of {', '.join(DOC_STATUSES)}")
    if not os.path.isfile(os.path.join(WIKI, "projects", slug + ".md")):
        out.append(f"{rel(path)}: no summary page projects/{slug}.md")
    return out


def stale_dates(line, today):
    """True when an open item names an event (weekday + date, e.g. 'Tue 15 Dec 2026') and every such date has passed."""
    found = []
    for d, mon, y in re.findall(r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]* (\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* (\d{4})\b", line):
        try:
            found.append(datetime.date(int(y), MONTHS[mon], int(d)))
        except ValueError:
            pass
    return found and max(found) < today


def main():
    fix = "--fix" in sys.argv
    by = sys.argv[sys.argv.index("--by") + 1] if "--by" in sys.argv[:-1] else os.environ.get("WIKI_AGENT", "unknown")
    changed = 0
    today = datetime.date.today()
    errors, warnings = [], []
    all_pages = list(pages())
    texts = {p: open(p, encoding="utf-8").read() for p in all_pages}
    inbound = {p: set() for p in all_pages}

    if "--pending" in sys.argv:
        queue = pending_raw(texts)
        for path in queue:
            print(path)
        print(f"{len(queue)} raw file(s) waiting for ingest")
        return 0

    for p, t in texts.items():
        body = strip_backlinks(t)
        for target in links_in(p, body):
            if not os.path.exists(target):
                errors.append(f"{rel(p)}: broken link -> {os.path.relpath(target, os.path.dirname(p))}")
            elif target in inbound and target != p:
                inbound[target].add(p)
        for c in citations_in(body):
            if not c.startswith("raw/") or not os.path.exists(os.path.join(ROOT, c)):
                errors.append(f"{rel(p)}: citation not found -> {c}")
        hrefs = [h.strip("<>") for _, _, cb in citation_spans(strip_code(body))
                 for h in re.findall(r"\]\((<[^>]*>|[^)]*)\)", cb)]
        for href in hrefs:
            target = os.path.normpath(os.path.join(os.path.dirname(p), href.replace("%20", " ")))
            if not os.path.exists(target):
                errors.append(f"{rel(p)}: citation link broken -> {href}")
        kind = re.search(r"^type:\s*(\w+)", t, flags=re.M)
        if kind and kind.group(1) == "doc":
            errors.extend(doc_problems(p, t))
        if kind and kind.group(1) in ("person", "topic", "project"):
            for line in strip_code(body).splitlines():
                s = line.strip()
                if s.startswith("- ") and not s.startswith("- [") and "src:" not in s and "](" not in s and len(s) > 40:
                    warnings.append(f"{rel(p)}: no citation: {s[:70]}")
        for line in body.splitlines():
            if line.strip().startswith("- [ ]") and stale_dates(line, today):
                warnings.append(f"{rel(p)}: open item with past date: {line.strip()[:80]}")

    for path in pending_raw(texts):
        warnings.append(f"{path}: not ingested yet (run wiki-ingest)")

    index = os.path.join(WIKI, "index.md")
    linked_from_index = set(links_in(index, texts.get(index, "")))
    for p in all_pages:
        if p != index and p not in linked_from_index:
            errors.append(f"{rel(p)}: not listed in wiki/index.md")

    for base in (RAW, WIKI):
        for d, _, files in os.walk(base):
            for f in files:
                fp = os.path.join(d, f)
                try:
                    content = open(fp, encoding="utf-8", errors="ignore").read()
                except OSError:
                    continue
                for pat in SECRETS:
                    for m in re.finditer(pat, content):
                        errors.append(f"{rel(fp)}: possible secret: {m.group(0)[:12]}…")

    if fix:
        for p, t in texts.items():
            new = linkify_citations(p, t)
            if os.path.basename(p) not in NO_BACKLINKS:
                srcs = sorted(inbound[p], key=rel)
                items = "\n".join(
                    f"- [{os.path.splitext(os.path.basename(s))[0]}]({os.path.relpath(s, os.path.dirname(p))})"
                    for s in srcs) or "- (none yet)"
                block = f"{BL_START}\n## Linked from\n\n{items}\n{BL_END}"
                if BL_START in new:
                    new = re.sub(re.escape(BL_START) + r".*?" + re.escape(BL_END), lambda _: block, new, flags=re.S)
                else:
                    new = new.rstrip("\n") + "\n\n" + block + "\n"
            if new != t:
                open(p, "w", encoding="utf-8").write(new)
                changed += 1
        print(f"fixed: {changed} page(s) updated (citations linked, 'Linked from' refreshed)")

    for e in errors:
        print("ERROR  ", e)
    for w in warnings:
        print("WARN   ", w)
    print(f"{len(all_pages)} pages · {len(errors)} errors · {len(warnings)} warnings")
    if "--no-log" not in sys.argv:
        if not os.path.exists(LINT_LOG):
            open(LINT_LOG, "w", encoding="utf-8").write(
                "# Lint log\n\nOne row per run of the wiki-lint script, appended automatically. Newest at the bottom.\n\n"
                "| When (local) | By | Mode | Pages | Errors | Warnings | Pages fixed |\n|---|---|---|---|---|---|---|\n")
        when = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
        by_cell = by.replace("|", "/")
        with open(LINT_LOG, "a", encoding="utf-8") as f:
            f.write(f"| {when} | {by_cell} | {'fix' if fix else 'check'} | {len(all_pages)} | {len(errors)} | {len(warnings)} | {changed} |\n")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
